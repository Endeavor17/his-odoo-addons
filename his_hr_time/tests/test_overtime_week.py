"""La semaine d'heures supplementaires (TO-BE 02b) : rapprochement, ecarts,
validation par la Responsable RH, partage paye / recupere."""

from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests.common import freeze_time

from .common import HisTimeCase, utc

SATURDAY = date(2027, 3, 13)
WEEK_A = date(2027, 3, 8)  # samedi 13 : jour de repos, regle x2
WEEK_B = date(2027, 3, 15)  # 45 h du lundi au vendredi : 5 h a x1,5 datees du dimanche 21
MONDAY_AFTER_A = "2027-03-15 06:00:00"
MONDAY_AFTER_B = "2027-03-22 06:00:00"


class OvertimeWeekCase(HisTimeCase):
    """Le monde des semaines : demandes, pointages, passage du lundi."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.reason = cls.env.ref("his_hr_time.overtime_reason_exams")
        cls.Week = cls.env["his.hr.overtime.week"]

    def _request(self, day=SATURDAY, hours=4, employee=None, approve=True, **vals):
        request = (
            self.env["his.hr.overtime.request"]
            .with_user(self.manager_user)
            .create(
                {
                    "employee_id": (employee or self.employee).id,
                    "date": day,
                    "time_start": 8.0,
                    "hours": hours,
                    "reason_id": self.reason.id,
                    **vals,
                }
            )
        )
        if approve:
            request.with_user(self.head_user).action_his_approve()
        return request

    def _work_saturday(self, until=12):
        self._punch("2027-03-13 08:00:00", "2027-03-13 %02d:00:00" % until)

    def _work_week_b(self):
        for day in range(15, 20):
            self._punch("2027-03-%02d 08:00:00" % day, "2027-03-%02d 18:00:00" % day)

    def _run_weeks(self, when=MONDAY_AFTER_A):
        with freeze_time(when):
            self.Week._cron_his_weeks()

    def _week(self, employee=None, monday=WEEK_A):
        return self.Week.sudo().search(
            [("employee_id", "=", (employee or self.employee).id), ("week_start", "=", monday)]
        )

    def _lines(self, employee=None, monday=WEEK_A):
        return self.env["hr.attendance.overtime.line"].search(
            [
                ("employee_id", "=", (employee or self.employee).id),
                ("date", ">=", monday),
                ("date", "<=", monday.replace(day=monday.day + 6)),
            ]
        )


class TestOvertimeWeek(OvertimeWeekCase):
    # --- Rapprochement et ecarts (Δ1-Δ3) ------------------------------------

    def test_lines_wait_for_the_week(self):
        self._request()
        self._work_saturday()
        self.assertEqual(set(self._lines().mapped("status")), {"to_approve"})

    def test_week_created_monday_with_deviation(self):
        self._request()
        self._work_saturday(until=14)
        self._run_weeks()
        week = self._week()
        self.assertEqual((week.approved_hours, week.worked_hours, week.deviation_hours), (4, 6, 2))
        self.assertEqual(week.deviation_state, "to_answer")
        self.assertEqual(week.state, "open")
        self.assertIn(self.manager_user, week.activity_ids.user_id)

    def test_week_without_deviation(self):
        self._request()
        self._work_saturday()
        self._run_weeks()
        self.assertEqual(self._week().deviation_state, "none")

    def test_unrequested_hours_are_deviation(self):
        self._punch("2027-03-13 08:00:00", "2027-03-13 11:00:00")
        self._run_weeks()
        week = self._week()
        self.assertEqual((week.approved_hours, week.deviation_hours, week.deviation_state), (0, 3, "to_answer"))

    def test_approved_not_worked_no_deviation(self):
        self._request()
        self._run_weeks()
        week = self._week()
        self.assertEqual((week.approved_hours, week.worked_hours, week.deviation_state), (4, 0, "none"))

    def test_cron_idempotent(self):
        self._request()
        self._work_saturday(until=14)
        self._run_weeks()
        self._run_weeks()
        self.assertEqual(len(self._week()), 1)
        self.assertEqual(len(self._week().activity_ids), 1)

    def test_manager_justifies_within_deadline(self):
        self._request()
        self._work_saturday(until=14)
        self._run_weeks()
        week = self._week().with_user(self.manager_user)
        with self.assertRaises(UserError):
            week.action_his_justify()
        week.deviation_comment = "Exam lasted longer"
        week.action_his_justify()
        self.assertEqual(week.deviation_state, "justified")

    def test_deviation_escalates_after_48h(self):
        self._request()
        self._work_saturday(until=14)
        self._run_weeks()
        with freeze_time("2027-03-17 07:00:00"):
            self.Week._cron_his_deviation_deadline()
        week = self._week()
        self.assertEqual(week.deviation_state, "escalated")
        self.assertIn(self.head_user, week.activity_ids.user_id)
        week.with_user(self.head_user).action_his_reject()
        self.assertEqual(week.deviation_state, "rejected")

    def test_manager_cannot_decide_own_or_other_team(self):
        self._line_week(self.manager_emp)
        with self.assertRaises(AccessError):
            self._week(self.manager_emp).with_user(self.manager_user).action_his_reject()
        self._punch("2027-03-13 08:00:00", "2027-03-13 11:00:00")
        self._run_weeks()
        with self.assertRaises(AccessError):
            self._week().with_user(self.attendance_user).action_his_reject()

    def _line_week(self, employee):
        self.env["hr.attendance.overtime.line"].sudo().create(
            {"employee_id": employee.id, "date": SATURDAY, "duration": 2, "amount_rate": 2.0}
        )
        self._run_weeks()

    # --- Validation (Δ4) et contrepartie (Δ5-Δ7) ------------------------------

    def test_validate_full_coverage(self):
        self._request()
        self._work_saturday()
        self._run_weeks()
        self._week().with_user(self.head_user).action_his_validate()
        lines = self._lines()
        self.assertEqual(set(lines.mapped("status")), {"approved"})
        self.assertAlmostEqual(sum(lines.mapped("manual_duration")), 4, places=2)
        self.assertEqual(self._week().state, "validated")

    def test_validation_blocked_while_deviation_open(self):
        self._request()
        self._work_saturday(until=14)
        self._run_weeks()
        result = self._week().with_user(self.head_user).action_his_validate()
        self.assertEqual(result["tag"], "display_notification")
        self.assertEqual(self._week().state, "open")

    def test_bulk_validation_skips_weeks_not_ready(self):
        self._request()
        self._work_saturday()
        self._punch("2027-03-13 08:00:00", "2027-03-13 11:00:00", pid="1002")  # l'enseignant, sans demande
        self._run_weeks()
        weeks = self._week() | self._week(self.teacher)
        weeks.with_user(self.head_user).action_his_validate()
        self.assertEqual(weeks.mapped("state"), ["validated", "open"])

    def test_rejected_deviation_keeps_approved_hours(self):
        self._request()
        self._work_saturday(until=14)
        self._run_weeks()
        week = self._week()
        week.with_user(self.manager_user).action_his_reject()
        week.with_user(self.head_user).action_his_validate()
        lines = self._lines()
        self.assertEqual(set(lines.mapped("status")), {"approved"})
        self.assertAlmostEqual(sum(lines.mapped("manual_duration")), 4, places=2)

    def test_justified_deviation_adds_hours(self):
        self._request()
        self._work_saturday(until=14)
        self._run_weeks()
        week = self._week().with_user(self.manager_user)
        week.deviation_comment = "Exam lasted longer"
        week.action_his_justify()
        week.with_user(self.head_user).action_his_validate()
        self.assertAlmostEqual(sum(self._lines().mapped("manual_duration")), 6, places=2)

    def test_nothing_approved_all_refused(self):
        self._punch("2027-03-13 08:00:00", "2027-03-13 11:00:00")
        self._run_weeks()
        week = self._week()
        week.with_user(self.manager_user).action_his_reject()
        week.with_user(self.head_user).action_his_validate()
        self.assertEqual(set(self._lines().mapped("status")), {"refused"})

    def test_rest_day_paid_and_credited(self):
        self._request()
        self._work_saturday()
        self._run_weeks()
        week = self._week()
        week.with_user(self.head_user).action_his_validate()
        self.assertEqual((week.rest_credit_hours, week.recovery_hours), (4, 0))
        self.assertFalse(sum(self._lines().mapped("his_recovered_hours")))

    def _week_b(self, consent="agree"):
        recovery = self._request(day=date(2027, 3, 16), hours=4, counterpart="recovery")
        getattr(recovery.with_user(self.employee_user), "action_his_%s" % consent)()
        self._request(day=date(2027, 3, 17), hours=1)
        self._work_week_b()
        self._run_weeks(MONDAY_AFTER_B)
        week = self._week(monday=WEEK_B)
        week.with_user(self.head_user).action_his_validate()
        return week

    def test_recovery_split(self):
        week = self._week_b()
        self.assertEqual((week.approved_hours, week.recovery_hours, week.rest_credit_hours), (5, 4, 0))
        lines = self._lines(monday=WEEK_B)
        self.assertAlmostEqual(sum(lines.mapped("manual_duration")), 5, places=2)
        self.assertAlmostEqual(sum(lines.mapped("his_recovered_hours")), 4, places=2)

    def test_declined_consent_paid(self):
        week = self._week_b(consent="decline")
        self.assertEqual(week.recovery_hours, 0)
        self.assertFalse(sum(self._lines(monday=WEEK_B).mapped("his_recovered_hours")))

    def test_validated_week_survives_attendance_rewrite(self):
        self._request()
        self._work_saturday(until=14)
        self._run_weeks()
        week = self._week()
        week.with_user(self.manager_user).action_his_reject()
        week.with_user(self.head_user).action_his_validate()
        attendance = self.env["hr.attendance"].search(
            [("employee_id", "=", self.employee.id), ("check_in", ">=", utc(2027, 3, 13, 0))]
        )
        attendance.sudo().write({"check_out": utc(2027, 3, 13, 14, 1)})
        lines = self._lines()
        self.assertEqual(set(lines.mapped("status")), {"approved"})
        self.assertAlmostEqual(sum(lines.mapped("manual_duration")), 4, places=2)

    def test_lines_only_change_through_the_week(self):
        self._request()
        self._work_saturday()
        line = self._lines()[:1]
        for user in (self.attendance_user, self.head_user):
            with self.assertRaises(AccessError):
                line.with_user(user).action_approve()

    def test_director_validates_officer_week(self):
        officer = self.attendance_user.employee_id
        self._line_week(officer)
        week = self._week(officer)
        week.with_user(self.director_user).action_his_reject()
        with self.assertRaises(AccessError):
            week.with_user(self.head_user).action_his_validate()
        week.with_user(self.director_user).action_his_validate()
        self.assertEqual(week.state, "validated")

    def test_auto_validation_mode(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.overtime_auto_validate", "True")
        self._request()
        self._work_saturday()
        self._run_weeks()
        with freeze_time(MONDAY_AFTER_A):
            self.Week._cron_his_auto_validate()
        self.assertEqual(self._week().state, "validated")
        self.assertEqual(set(self._lines().mapped("status")), {"approved"})

    def test_no_auto_validation_by_default(self):
        self._request()
        self._work_saturday()
        self._run_weeks()
        with freeze_time(MONDAY_AFTER_A):
            self.Week._cron_his_auto_validate()
        self.assertEqual(self._week().state, "open")

    # --- Revue : heures arrivees apres coup, lignes du systeme, semaines anciennes ----

    def test_late_punches_keep_approved_hours(self):
        self._request()
        self._run_weeks()
        self._week().with_user(self.head_user).action_his_validate()
        self.assertEqual(self._week().allowed_hours, 4)
        self._work_saturday()
        lines = self._lines()
        self.assertEqual(set(lines.mapped("status")), {"approved"})
        self.assertAlmostEqual(sum(lines.mapped("manual_duration")), 4, places=2)

    def test_open_anomaly_blocks_validation(self):
        self._request()
        self._work_saturday()
        self._run_weeks()
        self.Anomaly.sudo().create(
            {"employee_id": self.employee.id, "work_date": date(2027, 3, 10), "kind": "missing_punch", "minutes": 0}
        )
        with self.assertRaisesRegex(UserError, "anomal"):
            self._week().with_user(self.head_user).action_his_validate()

    def test_lines_belong_to_the_system(self):
        self._request()
        self._work_saturday()
        line = self._lines()[:1]
        Line = self.env["hr.attendance.overtime.line"]
        for user in (self.attendance_user, self.director_user):
            with self.subTest(user.name), self.assertRaises(AccessError), self.cr.savepoint():
                Line.with_user(user).create(
                    {"employee_id": self.employee.id, "date": SATURDAY, "duration": 2, "status": "approved"}
                )
        for vals in ({"duration": 9}, {"amount_rate": 3.0}):
            with self.subTest(vals), self.assertRaises(AccessError), self.cr.savepoint():
                line.with_user(self.attendance_user).write(vals)

    def test_validation_refreshes_a_stale_week(self):
        self._request()
        self._work_saturday()
        self._run_weeks()
        self.assertEqual(self._week().deviation_state, "none")
        self._punch("2027-03-13 14:00:00")  # sortie plus tardive, importee apres le passage du lundi
        self._week().with_user(self.head_user).action_his_validate()
        self.assertEqual((self._week().state, self._week().deviation_state), ("open", "to_answer"))
        self.assertIn(self.manager_user, self._week().activity_ids.user_id)

    def test_old_unapproved_lines_get_a_week(self):
        self.env["hr.attendance.overtime.line"].sudo().create(
            {"employee_id": self.employee.id, "date": date(2027, 1, 9), "duration": 2, "amount_rate": 2.0}
        )
        self._run_weeks()
        self.assertTrue(self._week(monday=date(2027, 1, 4)))
