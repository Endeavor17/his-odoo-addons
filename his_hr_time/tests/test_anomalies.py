import base64
from datetime import date, datetime, timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError

from .common import MONDAY, HisTimeCase, utc


class TestAnomalies(HisTimeCase):
    def _day_with_data(self):
        """Lundi : la salariee arrive a 8 h 30 et part a 16 h, l'enseignant ne pointe pas."""
        self._punch("2027-03-08 08:30:00", "2027-03-08 16:00:00")
        return self.Anomaly.sudo().search([("work_date", "=", MONDAY)])

    def test_absence_late_early_missing(self):
        self.manager_emp.write({"his_zk_personnel_id": "1003", "tz": "Africa/Algiers"})
        self._punch("2027-03-08 07:58:00", pid="1003")
        self._day_with_data()
        emp = {a.kind: a.minutes for a in self._anomalies(self.employee)}
        self.assertEqual(emp, {"late": 30, "early": 60})
        absence = self._anomalies(self.teacher)
        self.assertEqual((absence.kind, absence.minutes), ("absence", 480))
        self.assertEqual(absence.expected_start, utc(2027, 3, 8, 8))
        self.assertEqual(self._anomalies(self.manager_emp).kind, "missing_punch")

    def test_within_tolerance_is_no_anomaly(self):
        self._punch("2027-03-08 08:09:00", "2027-03-08 16:52:00")
        self.Anomaly._his_match_day(MONDAY)
        self.assertFalse(self._anomalies(self.employee))

    def test_no_import_day_raises_no_anomaly(self):
        self.assertFalse(self.Anomaly._his_match_day(MONDAY))
        self.Anomaly._his_match_day(MONDAY)
        alert = self.env["his.hr.time.alert"].search([("kind", "=", "no_data"), ("date", "=", MONDAY)])
        self.assertEqual(len(alert), 1)
        self.assertEqual(alert.activity_ids.user_id, self.attendance_user)
        # Les pointages arrivent : l'alerte est close.
        self._punch("2027-03-08 08:00:00", "2027-03-08 17:00:00")
        self.assertFalse(alert.activity_ids)
        self.assertTrue(self._anomalies(self.teacher))

    def test_no_alert_when_nobody_is_expected(self):
        self.Anomaly._his_match_day(date(2027, 3, 7))  # dimanche
        self.assertFalse(self.env["his.hr.time.alert"].search([("kind", "=", "no_data")]))

    def test_leave_entered_after_the_check_clears_the_anomaly(self):
        self._day_with_data()
        self.assertEqual(self._anomalies(self.teacher).kind, "absence")
        # Arret declare le lendemain (delai de 48 h) : l'absence disparait.
        sick = self.env["hr.leave"].create(
            {
                "employee_id": self.teacher.id,
                "holiday_status_id": self.env.ref("his_hr_leave.leave_type_sick").id,
                "request_date_from": MONDAY,
                "request_date_to": MONDAY,
            }
        )
        self.assertFalse(self._anomalies(self.teacher))
        # Arret annule : l'absence revient.
        sick.sudo().action_refuse()
        self.assertEqual(self._anomalies(self.teacher).kind, "absence")

    def test_public_holiday_entered_after_the_check_clears_the_anomaly(self):
        self._day_with_data()
        self.assertTrue(self._anomalies(self.teacher))
        holiday = self.env["resource.calendar.leaves"].create(
            {"name": "Moved holiday", "date_from": utc(2027, 3, 8, 0), "date_to": utc(2027, 3, 8, 23, 59)}
        )
        self.assertFalse(self._anomalies(self.teacher))
        self.assertFalse(self._anomalies(self.employee))
        holiday.unlink()
        self.assertTrue(self._anomalies(self.teacher))

    def test_nothing_before_the_matching_start_date(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.matching_start_date", "2027-03-08")
        self._punch("2027-03-05 08:30:00", "2027-03-05 16:00:00")
        self.assertFalse(self.Anomaly.sudo().search([("work_date", "=", date(2027, 3, 5))]))
        self.assertFalse(self.env["hr.attendance"].search([("employee_id", "=", self.employee.id)]))

    def test_double_badge_is_a_missing_punch(self):
        self._punch("2027-03-08 08:00:00", "2027-03-08 08:02:00")
        self.assertEqual(self._anomalies(self.employee).kind, "missing_punch")
        self.assertFalse(self.env["hr.attendance"].search([("employee_id", "=", self.employee.id)]))

    def test_feeder_import_of_a_past_day_raises_anomalies(self):
        feeder = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Turnstile Feeder",
                    "login": "feeder2@his.test",
                    "group_ids": [(6, 0, [self.env.ref("his_hr_time.group_hr_time_feed").id])],
                }
            )
        )
        self.Punch.with_user(feeder).his_import_rows(self._rows("2027-03-08 08:30:00", "2027-03-08 17:00:00"))
        self.assertEqual(self._anomalies(self.employee).kind, "late")
        self.assertEqual(self._anomalies(self.teacher).kind, "absence")

    def test_public_holiday_and_leave_cover(self):
        self.env["resource.calendar.leaves"].create(
            {"name": "Public holiday", "date_from": utc(2027, 3, 8, 0), "date_to": utc(2027, 3, 8, 23, 59)}
        )
        self._day_with_data()
        self.assertFalse(self._anomalies(self.teacher))
        self.assertFalse(self._anomalies(self.employee))

    def test_half_day_leave_covers_its_hours_only(self):
        # Conge valide le matin (ce que hr.leave pose) : l'arrivee a 13 h n'est pas un retard.
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Morning off",
                "resource_id": self.employee.resource_id.id,
                "calendar_id": self.calendar.id,
                "date_from": utc(2027, 3, 8, 8),
                "date_to": utc(2027, 3, 8, 12),
            }
        )
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Teacher morning off",
                "resource_id": self.teacher.resource_id.id,
                "calendar_id": self.calendar.id,
                "date_from": utc(2027, 3, 8, 8),
                "date_to": utc(2027, 3, 8, 12),
            }
        )
        self._punch("2027-03-08 13:00:00", "2027-03-08 17:00:00")
        self.Anomaly._his_match_day(MONDAY)
        self.assertFalse(self._anomalies(self.employee))
        # Absent l'apres-midi non couvert : absence de 4 h.
        self.assertEqual(self._anomalies(self.teacher).minutes, 240)

    def test_pending_sick_declaration_covers(self):
        self.env["hr.leave"].create(
            {
                "employee_id": self.teacher.id,
                "holiday_status_id": self.env.ref("his_hr_leave.leave_type_sick").id,
                "request_date_from": MONDAY,
                "request_date_to": MONDAY,
            }
        )
        self._day_with_data()
        self.assertFalse(self._anomalies(self.teacher))

    def test_rematch_keeps_justified_and_heals_open(self):
        self._day_with_data()
        absence = self._anomalies(self.teacher)
        absence.with_user(self.attendance_user).action_his_justify(self.env.ref("his_hr_time.reason_family"))
        late = self._anomalies(self.employee).filtered(lambda a: a.kind == "late")
        # La salariee avait pointe a 8 h 02 sur un autre lecteur : import tardif.
        self.Punch.his_import_rows(self._rows("2027-03-08 08:02:00", device="T2"))
        self.Anomaly._his_match_day(MONDAY)
        self.assertEqual(self._anomalies(self.teacher), absence)
        self.assertEqual(absence.state, "justified")
        self.assertFalse(late.exists())
        self.assertEqual(self._anomalies(self.employee).kind, "early")

    def test_notifications_off_by_default(self):
        anomalies = self._day_with_data()
        self.assertTrue(anomalies)
        self.assertFalse(anomalies.activity_ids)
        self.assertFalse(any(anomalies.mapped("deadline")))
        self.Anomaly._cron_his_deadline()
        self.assertEqual(set(anomalies.mapped("state")), {"open"})

    def test_deadline_turns_unjustified_when_notify_on(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.anomaly_notify", "True")
        self._day_with_data()
        late = self._anomalies(self.employee).filtered(lambda a: a.kind == "late")
        self.assertEqual(late.activity_ids.user_id, self.employee_user | self.manager_user)
        self.assertGreater(late.deadline, fields.Datetime.now())
        late.deadline = datetime.now() - timedelta(hours=1)
        self.Anomaly._cron_his_deadline()
        self.assertEqual(late.state, "unjustified")
        self.assertFalse(late.activity_ids)

    def test_employee_sees_only_own_anomalies(self):
        self._day_with_data()
        own = self._anomalies(self.employee)
        Anomaly = self.Anomaly.with_user(self.employee_user)
        self.assertEqual(Anomaly.search([]), own)
        teacher_absence = self._anomalies(self.teacher)
        with self.assertRaises(AccessError):
            teacher_absence.with_user(self.employee_user).read(["kind"])
        wizard = (
            self.env["his.hr.anomaly.justify"]
            .with_user(self.employee_user)
            .create(
                {
                    "anomaly_ids": [(6, 0, own.ids)],
                    "reason_id": self.env.ref("his_hr_time.reason_transport").id,
                    "note": "Medical detail",
                    "file": base64.b64encode(b"proof"),
                    "filename": "proof.pdf",
                }
            )
        )
        wizard.action_justify()
        self.assertEqual(set(own.mapped("state")), {"justified"})
        with self.assertRaises(AccessError):
            teacher_absence.with_user(self.employee_user).action_his_justify(self.env.ref("his_hr_time.reason_other"))
        # La responsable voit le motif de son equipe, jamais le detail ni la piece.
        mine = own.with_user(self.manager_user)
        self.assertEqual(mine.mapped("reason_id"), self.env.ref("his_hr_time.reason_transport"))
        with self.assertRaises(AccessError):
            mine.read(["note"])
        with self.assertRaises(AccessError):
            mine.read(["justification_file"])
        self.assertEqual(own[0].with_user(self.attendance_user).note, "Medical detail")

    def test_officer_accepts_or_refuses_with_reason(self):
        self._day_with_data()
        late, early = (self._anomalies(self.employee).filtered(lambda a, k=k: a.kind == k) for k in ("late", "early"))
        (late | early).with_user(self.employee_user).action_his_justify(self.env.ref("his_hr_time.reason_transport"))
        with self.assertRaises(AccessError):
            late.with_user(self.employee_user).action_his_accept()
        late.with_user(self.attendance_user).action_his_accept()
        self.assertEqual(late.state, "accepted")
        self.assertFalse(late.activity_ids)
        with self.assertRaises(UserError):
            early.with_user(self.attendance_user).action_his_refuse()
        early.with_user(self.attendance_user).decision_note = "No strike that day"
        early.with_user(self.attendance_user).action_his_refuse()
        self.assertEqual(early.state, "refused")

    def test_unjustified_absence_stops_accrual(self):
        self._day_with_data()
        before = self.teacher._his_non_accruing_days(date(2027, 3, 1), date(2027, 3, 31))
        self._anomalies(self.teacher).sudo().state = "unjustified"
        self.assertEqual(self.teacher._his_non_accruing_days(date(2027, 3, 1), date(2027, 3, 31)), before + 1)

    def test_untracked_employee_has_no_anomaly(self):
        self.teacher.sudo().his_time_tracked = False
        self._day_with_data()
        self.assertFalse(self._anomalies(self.teacher))

    def test_titre_dans_la_langue_du_lecteur(self):
        """Audit UX RH, bug 13 : « Late Arrival - ... - 2026-12-02 » dans une interface francaise."""
        from odoo.addons.his_hr_dossier.tests.common import his_french

        his_french(self, "his_hr_time")
        anomaly = self.env["his.hr.time.anomaly"].create(
            {
                "employee_id": self.employee.id,
                "kind": "late",
                "work_date": date(2026, 12, 2),
                "company_id": self.env.company.id,
            }
        )
        title = anomaly.with_context(lang="fr_FR").display_name
        self.assertTrue(title.startswith("Retard - "), title)
        self.assertIn("02/12/2026", title)
