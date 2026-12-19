from datetime import date, datetime, timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import freeze_time

from .common import HisTimeCase

SATURDAY = date(2027, 3, 13)
TUESDAY_NEXT = date(2027, 3, 16)


class TestOvertime(HisTimeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.reason = cls.env.ref("his_hr_time.overtime_reason_exams")
        cls.other_reason = cls.env.ref("his_hr_time.overtime_reason_repair")
        cls.employee_user.group_ids = [(4, cls.env.ref("his_hr_leave.group_hr_employee").id)]

    def _request(self, day=SATURDAY, hours=4, kind="planned", employee=None, user=None, **vals):
        return (
            self.env["his.hr.overtime.request"]
            .with_user(user or self.manager_user)
            .create(
                {
                    "employee_id": (employee or self.employee).id,
                    "date": day,
                    "time_start": 8.0,
                    "hours": hours,
                    "kind": kind,
                    "reason_id": self.reason.id,
                    **vals,
                }
            )
        )

    def _approved(self, **kwargs):
        request = self._request(**kwargs)
        request.with_user(self.head_user).action_his_approve()
        return request

    def _lines(self, day=SATURDAY):
        return self.env["hr.attendance.overtime.line"].search(
            [("employee_id", "=", self.employee.id), ("date", "=", day)]
        )

    def _work_saturday(self):
        self._punch("2027-03-13 08:00:00", "2027-03-13 12:00:00")

    # --- Demande (02a Δ1) ---------------------------------------------------

    def test_ruleset_and_validation_installed(self):
        self.assertEqual(self.employee.sudo().version_id.ruleset_id, self.env.ref("his_hr_time.ruleset_dz"))
        self.assertEqual(self.env.company.attendance_overtime_validation, "by_manager")

    def test_reason_required(self):
        with self.assertRaises(ValidationError):
            self._request(reason_id=False)

    def test_planned_start_in_employee_tz(self):
        self.assertEqual(self._request().planned_start, datetime(2027, 3, 13, 7, 0))

    def test_recovery_date_after_week(self):
        with self.assertRaises(ValidationError):
            self._request(counterpart="recovery", recovery_date=date(2027, 3, 14))
        request = self._request(counterpart="recovery", recovery_date=date(2027, 3, 15))
        self.assertEqual(request.recovery_date, date(2027, 3, 15))

    # --- Controles (Δ2) -------------------------------------------------------

    def test_notice_24h_blocks(self):
        with self.assertRaises(ValidationError):
            self._request(day=date(2027, 3, 10), hours=2)  # demain 8 h, dans 22 h
        self.assertTrue(self._request(day=date(2027, 3, 11), hours=2))

    def test_daily_cap_blocks(self):
        with self.assertRaises(ValidationError):
            self._request(day=TUESDAY_NEXT, hours=5)  # 8 h prevues + 5 h > 12 h
        self.assertTrue(self._request(day=TUESDAY_NEXT, hours=4))

    def test_weekly_cap_blocks(self):
        self._request(hours=5)
        with self.assertRaises(ValidationError):
            self._request(day=SATURDAY + timedelta(days=1), hours=4)  # 9 h > 8 h la semaine

    def test_monthly_cap_off_by_default_then_on(self):
        self._request(hours=4)
        self.env["ir.config_parameter"].sudo().set_param("his_hr.overtime_monthly_max_hours", 6)
        with self.assertRaises(ValidationError):
            self._request(day=date(2027, 3, 20), hours=3)

    def test_emergency_over_cap_accepted_and_flagged(self):
        yesterday = fields.Date.today() - timedelta(days=1)  # lundi, 8 h prevues
        request = self._request(day=yesterday, hours=5, kind="emergency")
        self.assertEqual(request.state, "approved")
        self.assertTrue(request.over_cap)
        self.assertTrue(request.to_regularise)

    # --- Decision (Δ3, Δ4, Δ5, Δ8) ------------------------------------------

    def test_planned_waits_for_hr_manager(self):
        request = self._request()
        self.assertEqual(request.state, "waiting")
        self.assertEqual(request.sudo().activity_ids.user_id, self.head_user)

    def test_manager_cannot_decide(self):
        request = self._request()
        with self.assertRaises(AccessError):
            request.with_user(self.manager_user).action_his_approve()
        with self.assertRaises(AccessError):
            request.with_user(self.manager_user).write({"state": "approved"})

    def test_head_approves_then_matching(self):
        request = self._approved()
        self.assertEqual(request.state, "approved")
        self.assertFalse(request.sudo().activity_ids.filtered(lambda a: a.user_id == self.head_user))
        self._work_saturday()
        lines = self._lines()
        self.assertAlmostEqual(sum(lines.mapped("duration")), 4, places=2)
        self.assertEqual(set(lines.mapped("status")), {"approved"})

    def test_waiting_request_does_not_approve_lines(self):
        self._request()
        self._work_saturday()
        self.assertEqual(set(self._lines().mapped("status")), {"to_approve"})

    def test_overtime_beyond_request_waits(self):
        self._approved(hours=2)
        self._work_saturday()
        self.assertEqual(set(self._lines().mapped("status")), {"to_approve"})

    def test_refusal_needs_reason(self):
        request = self._request()
        with self.assertRaises(UserError):
            request.with_user(self.head_user).action_his_refuse()
        request.with_user(self.head_user).refusal_reason = "No budget"
        request.with_user(self.head_user).action_his_refuse()
        self.assertEqual(request.state, "refused")

    def test_emergency_regularised_by_head(self):
        yesterday = fields.Date.today() - timedelta(days=1)
        request = self._request(day=yesterday, hours=3, kind="emergency")
        line = self.env["hr.attendance.overtime.line"].create(
            {"employee_id": self.employee.id, "date": yesterday, "duration": 3}
        )
        self.assertEqual(line.status, "approved")
        request.with_user(self.head_user).action_his_regularise()
        self.assertFalse(request.to_regularise)
        self.assertEqual(request.regularisation, "regularised")

    def test_refused_emergency_keeps_hours(self):
        yesterday = fields.Date.today() - timedelta(days=1)
        request = self._request(day=yesterday, hours=3, kind="emergency")
        request.with_user(self.head_user).action_his_refuse_emergency()
        self.assertEqual(request.state, "approved")
        self.assertEqual(request.regularisation, "refused")
        line = self.env["hr.attendance.overtime.line"].create(
            {"employee_id": self.employee.id, "date": yesterday, "duration": 3}
        )
        self.assertEqual(line.status, "approved")
        self.assertIn(self.manager_user, request.sudo().activity_ids.user_id)

    def test_head_submitted_request_goes_to_director(self):
        request = self._request(user=self.head_user)
        self.assertEqual(request.sudo().activity_ids.user_id, self.env.company._his_hr_user("director"))
        with self.assertRaises(AccessError):
            request.with_user(self.head_user).action_his_approve()
        request.with_user(self.director_user).action_his_approve()
        self.assertEqual(request.state, "approved")

    def test_escalation_before_start(self):
        request = self._request()
        with freeze_time("2027-03-13 04:00:00"):  # 5 h (heure d'Alger), 3 h avant le debut
            self.env["his.hr.overtime.request"]._cron_his_escalate()
            self.env["his.hr.overtime.request"]._cron_his_escalate()
        self.assertTrue(request.escalated)
        director = self.env.company._his_hr_user("director")
        self.assertEqual(len(request.sudo().activity_ids.filtered(lambda a: a.user_id == director)), 1)

    def test_no_escalation_early(self):
        request = self._request()
        self.env["his.hr.overtime.request"]._cron_his_escalate()
        self.assertFalse(request.escalated)

    def test_manager_requests_only_for_own_team(self):
        outsider = self.env["hr.employee"].create({"name": "Outsider"})
        with self.assertRaises(AccessError):
            self._request(employee=outsider)
        with self.assertRaises(AccessError):
            self._request(employee=self.manager_emp)
        with self.assertRaises(AccessError):
            self._request(user=self.employee_user)

    def test_decided_request_frozen(self):
        request = self._approved()
        for vals in (
            {"employee_id": self.manager_emp.id},
            {"hours": 10},
            {"date": SATURDAY + timedelta(days=1)},
            {"counterpart": "recovery"},
            {"reason_id": self.other_reason.id},
        ):
            with self.assertRaises(AccessError):
                request.with_user(self.manager_user).write(vals)
        self.assertEqual(request.requested_by_id, self.manager_user)

    def test_weekday_overtime_beyond_40_hours_preapproved(self):
        # Semaine du 15 mars : 9 h par jour (pause deduite), 45 h ; la regle des
        # 40 h date l'excedent en fin de semaine.
        self._approved(day=TUESDAY_NEXT, hours=4)
        self._approved(day=TUESDAY_NEXT + timedelta(days=1), hours=1)
        for day in range(15, 20):
            self._punch("2027-03-%02d 08:00:00" % day, "2027-03-%02d 18:00:00" % day)
        lines = self.env["hr.attendance.overtime.line"].search(
            [
                ("employee_id", "=", self.employee.id),
                ("date", ">=", date(2027, 3, 15)),
                ("date", "<=", date(2027, 3, 21)),
            ]
        )
        self.assertTrue(lines)
        self.assertEqual(set(lines.mapped("status")), {"approved"})

    # --- Salarie : notification et accord (Δ6) ------------------------------

    def test_employee_notified_and_agrees_recovery(self):
        request = self._approved(counterpart="recovery")
        self.assertIn(self.employee_user, request.sudo().activity_ids.user_id)
        request.with_user(self.employee_user).action_his_agree()
        self.assertEqual(request.consent, "agreed")
        self.assertFalse(request.consent_paper)
        self.assertTrue(request.his_recovers)

    def test_employee_declines_switches_to_pay(self):
        request = self._approved(counterpart="recovery")
        request.with_user(self.employee_user).action_his_decline()
        self.assertEqual(request.consent, "declined")
        self.assertEqual(request.counterpart, "pay")
        self.assertFalse(request.his_recovers)

    def test_paper_consent_only_without_account(self):
        request = self._approved(counterpart="recovery")
        with self.assertRaises(AccessError):
            request.with_user(self.manager_user).action_his_agree()
        paper = self._approved(employee=self.teacher, counterpart="recovery")
        self.assertIn(self.manager_user, paper.sudo().activity_ids.user_id)
        paper.with_user(self.manager_user).action_his_agree()
        self.assertEqual(paper.consent, "agreed")
        self.assertTrue(paper.consent_paper)

    def test_other_employee_cannot_agree(self):
        request = self._approved(employee=self.teacher, counterpart="recovery")
        with self.assertRaises(AccessError):
            request.with_user(self.employee_user).action_his_agree()

    def test_consent_only_once_and_only_when_approved(self):
        waiting = self._request(counterpart="recovery")
        with self.assertRaises(UserError):
            waiting.with_user(self.employee_user).action_his_agree()
        request = self._approved(counterpart="recovery")
        request.with_user(self.employee_user).action_his_agree()
        with self.assertRaises(UserError):
            request.with_user(self.employee_user).action_his_decline()

    def test_employee_reads_only_own_requests(self):
        own = self._request()
        other = self._request(employee=self.teacher)
        Request = self.env["his.hr.overtime.request"].with_user(self.employee_user)
        self.assertEqual(Request.search([]), own)
        with self.assertRaises(AccessError):
            other.with_user(self.employee_user).read(["hours"])

    # --- Motif repete (Δ7) ------------------------------------------------------

    def _month_request(self, when, employee):
        with freeze_time(when):
            self._approved(day=fields.Date.today() + timedelta(days=3), hours=2, employee=employee)

    def test_recurring_reason_alert(self):
        department = self.env["hr.department"].create({"name": "Maintenance (test)"})
        (self.employee | self.teacher).department_id = department
        for when in ("2027-03-09 10:00:00", "2027-04-06 10:00:00", "2027-05-04 10:00:00"):
            self._month_request(when, self.employee)
        Alert = self.env["his.hr.time.alert"]
        Alert._cron_his_monthly(today=date(2027, 6, 2))
        Alert._cron_his_monthly(today=date(2027, 6, 3))
        alerts = Alert.sudo().search([("kind", "=", "recurring_reason")])
        self.assertEqual(len(alerts), 1)
        self.assertEqual((alerts.department_id, alerts.overtime_reason_id), (department, self.reason))
        self.assertEqual(alerts.activity_ids.user_id, self.env.company._his_hr_user("director"))
        self.assertEqual(alerts.with_user(self.director_user).read(["kind"])[0]["kind"], "recurring_reason")

    def test_no_alert_when_month_missing(self):
        department = self.env["hr.department"].create({"name": "Hygiene (test)"})
        self.employee.department_id = department
        for when in ("2027-03-09 10:00:00", "2027-05-04 10:00:00"):
            self._month_request(when, self.employee)
        self.env["his.hr.time.alert"]._cron_his_monthly(today=date(2027, 6, 2))
        self.assertFalse(self.env["his.hr.time.alert"].sudo().search([("kind", "=", "recurring_reason")]))

    # --- Revue : direction, gardes, urgence du lendemain, accord papier -------

    def test_director_reads_and_decides_head_submitted_request(self):
        request = self._request(user=self.head_user)
        self.env.invalidate_all()
        Request = self.env["his.hr.overtime.request"].with_user(self.director_user)
        self.assertIn(request, Request.search([]))
        self.assertTrue(request.with_user(self.director_user).read(["state"]))
        request.with_user(self.director_user).refusal_reason = "Not needed"
        request.with_user(self.director_user).action_his_refuse()
        self.assertEqual(request.state, "refused")

    def test_director_writes_only_the_refusal_reason(self):
        request = self._request(user=self.head_user)
        with self.assertRaises(AccessError):
            request.with_user(self.director_user).write({"reason": "changed"})

    def test_manager_cannot_clear_flags(self):
        yesterday = fields.Date.today() - timedelta(days=1)
        request = self._request(day=yesterday, hours=5, kind="emergency")
        for vals in ({"over_cap": False}, {"escalated": True}, {"refusal_reason": "x"}):
            with self.assertRaises(AccessError):
                request.with_user(self.manager_user).write(vals)

    def test_own_rule_gives_read_only(self):
        rule = self.env.ref("his_hr_time.rule_overtime_own")
        self.assertEqual(
            (rule.perm_read, rule.perm_write, rule.perm_create, rule.perm_unlink), (True, False, False, False)
        )

    def test_emergency_for_tomorrow_morning(self):
        request = self._request(day=date(2027, 3, 10), hours=2, kind="emergency")
        self.assertEqual(request.state, "approved")
        with self.assertRaises(ValidationError):
            self._request(day=date(2027, 3, 12), hours=2, kind="emergency")

    def test_paper_consent_by_requester_when_manager_has_no_account(self):
        boss = self.env["hr.employee"].create({"name": "Chef sans compte", "parent_id": self.manager_emp.id})
        worker = self.env["hr.employee"].create({"name": "Agent sans compte", "parent_id": boss.id})
        request = self._approved(employee=worker, counterpart="recovery")
        self.assertIn(self.manager_user, request.sudo().activity_ids.user_id)
        request.with_user(self.manager_user).action_his_agree()
        self.assertTrue(request.consent_paper)

    def test_dual_role_cannot_decide_own_submission(self):
        self.head_user.group_ids = [(4, self.env.ref("his_hr_dossier.group_hr_director").id)]
        request = self._request(user=self.head_user)
        with self.assertRaises(AccessError):
            request.with_user(self.head_user).action_his_approve()

    def test_no_escalation_of_director_requests(self):
        request = self._request(user=self.head_user)
        director = self.env.company._his_hr_user("director")
        with freeze_time("2027-03-13 04:00:00"):
            self.env["his.hr.overtime.request"]._cron_his_escalate()
        self.assertEqual(len(request.sudo().activity_ids.filtered(lambda a: a.user_id == director)), 1)
