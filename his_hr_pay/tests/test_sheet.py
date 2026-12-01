from datetime import date

from odoo.addons.his_hr_time.tests.common import utc
from odoo.exceptions import AccessError, UserError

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

    def test_leave_across_months_split(self):
        sick = self.env.ref("his_hr_leave.leave_type_sick")
        self.assertTrue(sick.his_calendar_days)
        self._leave(sick, date(2027, 2, 25), date(2027, 3, 3), self.teacher)
        self.assertEqual(self._quantities(self._sheet(FEB), self.teacher)[self.item("sick")], 4)
        self.assertEqual(self._quantities(self._sheet(MAR), self.teacher)[self.item("sick")], 3)

    def test_off_sheet_employee_absent(self):
        self.teacher.his_on_pay_sheet = False
        self.assertFalse(self._quantities(self._sheet(), self.teacher))

    def test_cron_creates_previous_month_once(self):
        self.Sheet._cron_his_monthly(today=date(2027, 3, 2))
        self.assertFalse(self.Sheet.search([]))
        self.Sheet._cron_his_monthly(today=MAR)
        self.Sheet._cron_his_monthly(today=MAR)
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
        sheet.with_user(self.head_user).action_reopen("Late sick certificate")
        self.assertEqual(sheet.state, "draft")
        self.assertIn("Late sick certificate", sheet.message_ids[0].body)
