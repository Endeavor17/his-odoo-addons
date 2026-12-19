from datetime import date

from odoo.addons.his_hr_time.tests.common import utc
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import freeze_time

from .common import FEB, MAR, HisPayCase


class TestSheet(HisPayCase):
    def test_quantities_by_item(self):
        self._february()
        sheet = self._sheet()
        self.assertEqual(sheet.name, "Pay sheet 2027-02")
        self.assertEqual(
            self._quantities(sheet),
            {
                self.item("annual"): 3,
                self.item("absence_paid"): 1,
                self.item("absence_unjustified"): 1,
                self.item("late_minutes"): 25,
                self.item("overtime_150"): 4,
                self.item("worked_days"): 15,
            },
        )
        self.assertEqual(self._quantities(sheet, self.teacher), {self.item("worked_days"): 20})
        self.assertNotIn("missing_rate", sheet.issue_ids.mapped("kind"))

    def test_weekend_inside_leave_counts_once(self):
        # Du vendredi au mardi : 5 jours calendaires de conge, 3 jours ouvres en moins.
        self._leave(self.annual, date(2027, 2, 19), date(2027, 2, 23))
        quantities = self._quantities(self._sheet())
        self.assertEqual(quantities[self.item("annual")], 5)
        self.assertEqual(quantities[self.item("worked_days")], 17)

    def test_recovered_overtime_not_paid(self):
        self._overtime(date(2027, 2, 6), 2, rate=0.0)
        sheet = self._sheet()
        self.assertNotIn(self.item("overtime_150"), self._quantities(sheet))
        self.assertNotIn("missing_rate", sheet.issue_ids.mapped("kind"))

    def test_leave_type_without_item_still_off_and_flagged(self):
        exceptional = self.env.ref("his_hr_leave.leave_type_exceptional")
        exceptional.his_pay_item_id = False
        self._leave(exceptional, date(2027, 2, 8), date(2027, 2, 9))
        sheet = self._sheet()
        self.assertEqual(self._quantities(sheet)[self.item("worked_days")], 18)
        self.assertIn("leave_no_item", sheet.issue_ids.mapped("kind"))

    def test_employee_without_contract_start_is_on_the_sheet(self):
        old = self.env["hr.employee"].create({"name": "Legacy Staff"})
        old.sudo().version_id.contract_date_start = False
        self.assertEqual(self._quantities(self._sheet(), old), {self.item("worked_days"): 20})

    def test_leave_across_months_split(self):
        sick = self.env.ref("his_hr_leave.leave_type_sick")
        self.assertTrue(sick.his_calendar_days)
        self._leave(sick, date(2027, 2, 25), date(2027, 3, 3), self.teacher)
        february = self._quantities(self._sheet(FEB), self.teacher)
        self.assertEqual(february[self.item("sick")], 4)
        self.assertEqual(february[self.item("worked_days")], 18)
        self.assertEqual(self._quantities(self._sheet(MAR), self.teacher)[self.item("sick")], 3)

    def test_off_sheet_employee_absent(self):
        self.teacher.his_on_pay_sheet = False
        self.assertFalse(self._quantities(self._sheet(), self.teacher))

    def test_cron_creates_previous_month_once(self):
        # Le passage du 1er a ete manque : celui du 2 rattrape.
        self.Sheet._cron_his_monthly(today=date(2027, 3, 2))
        self.Sheet._cron_his_monthly(today=date(2027, 3, 3))
        sheet = self.Sheet.search([])
        self.assertEqual((len(sheet), sheet.month), (1, FEB))
        self.assertTrue(sheet.line_ids)
        self.assertEqual(sheet.activity_ids.user_id, self.attendance_user)

    def test_recompute_only_in_draft(self):
        sheet = self._locked()
        with self.assertRaises(UserError):
            sheet.action_compute()
        with self.assertRaises(AccessError):
            self.Sheet.with_user(self.employee_user).create({"month": MAR})

    def test_state_only_through_the_buttons(self):
        sheet = self._locked()
        with self.assertRaises(AccessError):
            sheet.with_user(self.attendance_user).write({"state": "draft"})
        with self.assertRaises(AccessError):
            self.Sheet.with_user(self.attendance_user).create({"month": MAR, "state": "locked"})

    def test_issues_listed(self):
        self._anomaly(date(2027, 2, 8), "late", "open", 20)
        self._anomaly(date(2027, 2, 9), "late", "justified", 20)
        self._overtime(date(2027, 2, 10), 2, status="to_approve")
        self._overtime(date(2027, 2, 11), 2, rate=3.0)
        self.env["hr.leave"].create(
            {
                "employee_id": self.employee.id,
                "holiday_status_id": self.annual.id,
                "request_date_from": date(2027, 2, 22),
                "request_date_to": date(2027, 2, 22),
            }
        )
        self.Punch.his_import_rows(self._rows("2027-02-12 08:00:00", pid="9999"))
        self.teacher.resource_calendar_id = False
        kinds = set(self._sheet().issue_ids.mapped("kind"))
        self.assertEqual(
            kinds,
            {"open_anomaly", "undecided", "overtime", "leave", "unmatched_punch", "no_schedule", "missing_rate"},
        )

    def test_lock_blocked_by_issues_unless_forced(self):
        self._anomaly(date(2027, 2, 8), "late", "open", 20)
        sheet = self._sheet()
        with self.assertRaises(UserError):
            sheet.action_lock()
        action = sheet.action_his_lock()
        self.assertEqual(action["res_model"], "his.hr.pay.reason")
        self.env["his.hr.pay.reason"].with_user(self.attendance_user).create(
            {"sheet_id": sheet.id, "mode": "force", "reason": "Accepted with the manager"}
        ).action_confirm()
        self.assertEqual(sheet.state, "locked")
        self.assertIn("Accepted with the manager", sheet.message_ids[0].body)

    def test_locked_month_refuses_human_changes(self):
        self._locked()
        line = self._overtime(date(2027, 2, 10), 2, status="to_approve")
        with self.assertRaises(UserError):
            line.with_user(self.attendance_user).action_approve()
        own = self._anomaly(date(2027, 2, 8), "late", "open", 20)
        with self.assertRaises(UserError):
            own.with_user(self.employee_user).action_his_justify(self.env.ref("his_hr_time.reason_transport"))
        leave = (
            self.env["hr.leave"]
            .sudo()
            .create(
                {
                    "employee_id": self.employee.id,
                    "holiday_status_id": self.annual.id,
                    "request_date_from": date(2027, 2, 22),
                    "request_date_to": date(2027, 2, 22),
                }
            )
        )
        with self.assertRaises(UserError):
            leave.with_user(self.manager_user).action_approve()
        with self.assertRaises(UserError):
            self.env["hr.attendance"].with_user(self.attendance_user).create(
                {"employee_id": self.employee.id, "check_in": utc(2027, 2, 10, 8), "check_out": utc(2027, 2, 10, 17)}
            )
        # Le systeme passe : import des pointages par l'agent.
        result = self.Punch.with_user(self.attendance_user).his_import_rows(
            self._rows("2027-02-10 08:00:00", "2027-02-10 17:00:00")
        )
        self.assertEqual(result["created"], 2)

    def test_locked_overtime_survives_core_recompute(self):
        att = (
            self.env["hr.attendance"]
            .sudo()
            .create(
                {"employee_id": self.employee.id, "check_in": utc(2027, 2, 27, 8), "check_out": utc(2027, 2, 27, 12)}
            )
        )
        lines = self.env["hr.attendance.overtime.line"].search([("employee_id", "=", self.employee.id)])
        self.assertTrue(lines)
        lines.write({"status": "approved"})
        self._locked()
        att._update_overtime()
        lines = self.env["hr.attendance.overtime.line"].search([("employee_id", "=", self.employee.id)])
        self.assertEqual(set(lines.mapped("status")), {"approved"})
        # La pre-approbation (systeme) ne touche pas un mois verrouille.
        waiting = self._overtime(date(2027, 2, 10), 2, status="to_approve")
        waiting.sudo().write({"status": "approved"})
        self.assertEqual(waiting.status, "to_approve")

    def test_extending_a_leave_beyond_a_locked_month(self):
        sick = self.env["hr.leave"].create(
            {
                "employee_id": self.teacher.id,
                "holiday_status_id": self.env.ref("his_hr_leave.leave_type_sick").id,
                "request_date_from": date(2027, 2, 22),
                "request_date_to": date(2027, 3, 5),
            }
        )
        self._locked()
        sick.with_user(self.admin_user).write({"request_date_to": date(2027, 3, 10)})
        self.assertEqual(sick.request_date_to, date(2027, 3, 10))
        with self.assertRaises(UserError):
            sick.with_user(self.admin_user).write({"request_date_to": date(2027, 2, 25)})

    def test_rematch_skips_locked_days(self):
        self._locked()
        self.Punch.his_import_rows(self._rows("2027-02-10 08:30:00", "2027-02-10 17:00:00"))
        self.assertFalse(self.Anomaly.sudo().search([("work_date", "=", date(2027, 2, 10))]))

    def test_only_hr_manager_reopens(self):
        sheet = self._locked()
        with self.assertRaises(AccessError):
            sheet.with_user(self.attendance_user).action_reopen("Mistake")
        with self.assertRaises(UserError):
            sheet.with_user(self.head_user).action_reopen(" ")
        # Pointages arrives pendant le verrou : gardes, repris a la reouverture.
        self.Punch.his_import_rows(self._rows("2027-02-10 08:30:00", "2027-02-10 17:00:00"))
        self.assertFalse(self.env["hr.attendance"].search([("employee_id", "=", self.employee.id)]))
        sheet.with_user(self.head_user).action_reopen("Late sick certificate")
        self.assertEqual(sheet.state, "draft")
        self.assertTrue(self.env["hr.attendance"].search([("employee_id", "=", self.employee.id)]))
        self.assertEqual(self._anomalies(self.employee, date(2027, 2, 10)).kind, "late")
        self.assertTrue(any("Late sick certificate" in (m.body or "") for m in sheet.message_ids))

    def test_titre_de_la_feuille_dans_la_langue_du_lecteur(self):
        """Audit UX RH, bug 13 : « Pay sheet 2026-11 » dans une interface francaise."""
        from odoo.addons.his_hr_dossier.tests.common import his_french

        his_french(self, "his_hr_pay")
        sheet = self._sheet()
        title = sheet.with_context(lang="fr_FR").display_name
        self.assertTrue(title.startswith("Feuille de paie "), title)
        self.assertNotIn("-", title)

    def test_own_leave_cancel_respects_the_lock(self):
        emp = self.admin_user.employee_id
        leave = self._leave(
            self.env.ref("his_hr_leave.leave_type_unpaid"), date(2027, 2, 8), date(2027, 2, 9), employee=emp
        )
        self._locked()
        wizard = (
            self.env["hr.holidays.cancel.leave"]
            .with_user(self.admin_user)
            .create({"leave_id": leave.id, "reason": "x"})
        )
        with self.assertRaisesRegex(UserError, "is locked"):
            wizard.action_cancel_leave()

    def test_recompute_key_does_not_open_a_locked_month(self):
        line = self._overtime(date(2027, 2, 5), 4)
        self._locked()
        with self.assertRaisesRegex(UserError, "is locked"):
            line.with_user(self.attendance_user).with_context(his_overtime_recompute=True).write({"duration": 40})


class TestSheetOvertimeWeeks(HisPayCase):
    """La semaine d'heures supplementaires (TO-BE 02b) vue de la paie."""

    def test_recovered_hours_not_paid(self):
        line = self._overtime(date(2027, 2, 5), 4)
        line.sudo().his_recovered_hours = 3
        self.assertEqual(self._quantities(self._sheet())[self.item("overtime_150")], 1)

    def test_fully_recovered_line_not_on_sheet(self):
        line = self._overtime(date(2027, 2, 5), 4)
        line.sudo().his_recovered_hours = 4
        self.assertNotIn(self.item("overtime_150"), self._quantities(self._sheet()))

    def test_open_week_flagged_on_sheet(self):
        self.env["his.hr.overtime.week"].sudo().create(
            {"employee_id": self.employee.id, "week_start": date(2027, 2, 8)}
        )
        issues = self._sheet().issue_ids.filtered(lambda i: i.kind == "overtime")
        self.assertIn("2027-02-08", " ".join(issues.mapped("description")))

    def test_validate_week_in_locked_month_refused(self):
        self._overtime(date(2027, 2, 13), 2, rate=2.0, status="to_approve")
        week = (
            self.env["his.hr.overtime.week"]
            .sudo()
            .create({"employee_id": self.employee.id, "week_start": date(2027, 2, 8), "deviation_state": "rejected"})
        )
        self._locked()
        with self.assertRaisesRegex(UserError, "locked"):
            week.with_user(self.head_user).action_his_validate()
        self.assertEqual(week.state, "open")

    def _week(self, monday=date(2027, 2, 8)):
        return self.env["his.hr.overtime.week"].sudo().create({"employee_id": self.employee.id, "week_start": monday})

    def test_auto_validation_skips_locked_weeks(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.overtime_auto_validate", "True")
        self._overtime(date(2027, 2, 13), 2, rate=2.0, status="to_approve")
        week = self._week()
        week.sudo().deviation_state = "rejected"
        self._locked()
        self.env["his.hr.overtime.week"]._cron_his_auto_validate()
        self.assertEqual(week.state, "open")

    def test_week_spanning_a_locked_month_validates_when_its_lines_are_after(self):
        # Semaine du lundi 29 mars au dimanche 4 avril : l'excedent des 40 h est date du dimanche.
        self._overtime(date(2027, 4, 4), 2, status="to_approve")
        week = self._week(monday=date(2027, 3, 29))
        week.sudo().deviation_state = "rejected"
        with freeze_time("2027-04-05 10:00:00"):
            self._locked(MAR)
            week.with_user(self.head_user).action_his_validate()
        self.assertEqual(week.state, "validated")

    def test_reopen_reapplies_week_decisions(self):
        line = self._overtime(date(2027, 2, 13), 3, rate=1.5, status="to_approve")
        week = self._week()
        week.sudo().write({"state": "validated", "allowed_hours": 2, "recovery_hours": 1})
        week._his_apply_to_lines()
        self.assertEqual((line.manual_duration, line.his_recovered_hours), (2, 1))
        sheet = self._locked()
        # Le coeur recree la ligne pendant le verrou : seul le statut est garde.
        line.sudo().with_context(his_overtime_recompute=True).write({"manual_duration": 3, "his_recovered_hours": 0})
        sheet.with_user(self.head_user).action_reopen("correction")
        self.assertEqual((line.manual_duration, line.his_recovered_hours), (2, 1))

    def _credit(self, origin, paid, day=date(2027, 2, 10)):
        credit = (
            self.env["hr.leave.allocation"]
            .sudo()
            .create(
                {
                    "name": "Recovery",
                    "employee_id": self.employee.id,
                    "holiday_status_id": self.env.ref("his_hr_time.leave_type_recovery").id,
                    "number_of_days": 1,
                    "date_from": date(2027, 1, 10),
                    "date_to": date(2027, 2, 9),
                    "his_origin": origin,
                }
            )
        )
        if credit.state != "validate":
            credit.action_approve()
        credit.write({"his_paid_hours": paid, "his_paid_date": day, "his_derogation": "paid"})
        return credit

    def test_unused_recovery_paid_by_origin(self):
        self._credit("overtime", 3)
        self._credit("rest_day", 2)
        self._credit("overtime", 5, day=date(2027, 3, 2))
        quantities = self._quantities(self._sheet())
        self.assertEqual(quantities[self.item("recovery_unused_overtime")], 3)
        self.assertEqual(quantities[self.item("recovery_unused_rest")], 2)

    def test_recovery_leave_counts_as_worked(self):
        credit = self._credit("overtime", 0)
        credit.write({"date_to": date(2027, 2, 28), "his_derogation": False})
        credit._his_create_leave(date(2027, 2, 10), 4)
        sheet = self._sheet()
        self.assertNotIn("leave_no_item", sheet.issue_ids.mapped("kind"))
        self.assertEqual(self._quantities(sheet)[self.item("worked_days")], 20)

    def test_only_paid_recovery_credits_reach_the_sheet(self):
        credit = self._credit("overtime", 3)
        credit.sudo().his_derogation = False
        self.assertNotIn(self.item("recovery_unused_overtime"), self._quantities(self._sheet()))

    def test_recovery_paid_into_a_locked_month_refused(self):
        self._locked()
        credit = self._credit("overtime", 0)
        credit.sudo().write({"his_derogation": "asked", "his_paid_hours": 0, "his_paid_date": False})
        wizard = (
            self.env["his.hr.recovery.derogation"]
            .with_user(self.director_user)
            .create({"allocation_id": credit.id, "decision": "pay"})
        )
        with freeze_time("2027-02-26 10:00:00"), self.assertRaisesRegex(UserError, "locked"):
            wizard.action_confirm()
