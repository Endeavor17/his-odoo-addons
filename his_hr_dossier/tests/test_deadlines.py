from datetime import date, timedelta

from odoo import fields

from .common import HisHrCase


class TestDeadlines(HisHrCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Deadline = cls.env["his.hr.deadline"]
        cls.today = fields.Date.today()

    def _contract_end(self, employee, value):
        employee.version_id.sudo().contract_date_end = value

    def _deadline(self, employee, kind="contract_end"):
        return self.Deadline.search(
            [("employee_id", "=", employee.id), ("kind", "=", kind), ("state", "not in", ("done", "cancelled"))]
        )

    def _activities(self, deadline):
        return self.env["mail.activity"].search([("res_model", "=", "his.hr.deadline"), ("res_id", "=", deadline.id)])

    def test_contract_end_creates_one_deadline(self):
        self._contract_end(self.employee, date(2027, 3, 31))
        dl = self._deadline(self.employee)
        self.assertEqual(len(dl), 1)
        self.assertEqual(dl.date, date(2027, 3, 31))
        self.assertEqual(dl.owner_id, self.admin_user)

    def test_trial_end_creates_its_deadline(self):
        self.employee.version_id.sudo().trial_date_end = self.today + timedelta(days=90)
        self.assertEqual(len(self._deadline(self.employee, "trial_end")), 1)

    def test_moving_the_date_after_alert_reopens(self):
        self._contract_end(self.employee, self.today + timedelta(days=20))
        dl = self._deadline(self.employee)
        self.Deadline._cron_process(self.today)
        self.assertEqual(dl.state, "alerted")
        self._contract_end(self.employee, self.today + timedelta(days=80))
        self.assertEqual(self._deadline(self.employee), dl)
        self.assertEqual(dl.state, "open")
        self.assertEqual(dl.date, self.today + timedelta(days=80))

    def test_clearing_the_date_cancels(self):
        self._contract_end(self.employee, self.today + timedelta(days=20))
        dl = self._deadline(self.employee)
        self._contract_end(self.employee, False)
        self.assertEqual(dl.state, "cancelled")
        self.assertFalse(self._deadline(self.employee))

    def test_unrelated_write_keeps_one_deadline(self):
        self._contract_end(self.employee, self.today + timedelta(days=20))
        dl = self._deadline(self.employee)
        dl.action_done()
        self.employee.version_id.sudo().write({"contract_date_end": self.today + timedelta(days=20)})
        self.assertEqual(self.Deadline.search_count([("employee_id", "=", self.employee.id)]), 1)

    def test_cron_steps_one_state_per_run(self):
        self._contract_end(self.employee, self.today + timedelta(days=5))
        dl = self._deadline(self.employee)
        for expected in ("alerted", "reminded", "escalated"):
            self.Deadline._cron_process(self.today)
            self.assertEqual(dl.state, expected)

    def test_cron_twice_same_day_no_duplicate_activity(self):
        self._contract_end(self.employee, self.today + timedelta(days=20))
        dl = self._deadline(self.employee)
        self.Deadline._cron_process(self.today)
        self.Deadline._cron_process(self.today)
        self.assertEqual(len(self._activities(dl)), 1)

    def test_done_or_cancelled_leaves_no_open_task(self):
        self._contract_end(self.employee, self.today + timedelta(days=20))
        dl = self._deadline(self.employee)
        self.Deadline._cron_process(self.today)
        self.assertTrue(self._activities(dl))
        dl.action_done()
        self.assertFalse(self._activities(dl))
        self._contract_end(self.employee, self.today + timedelta(days=25))
        moved = self._deadline(self.employee)
        self.Deadline._cron_process(self.today)
        moved.action_cancel()
        self.assertFalse(self._activities(moved))

    def test_no_deadline_created_in_the_past(self):
        self._contract_end(self.employee, self.today - timedelta(days=3))
        self.assertFalse(self._deadline(self.employee))

    def test_not_yet_due_stays_open(self):
        self._contract_end(self.employee, self.today + timedelta(days=60))
        dl = self._deadline(self.employee)
        self.Deadline._cron_process(self.today)
        self.assertEqual(dl.state, "open")
        self.assertFalse(self._activities(dl))

    def test_escalation_goes_to_hr_head(self):
        self._contract_end(self.employee, self.today + timedelta(days=5))
        dl = self._deadline(self.employee)
        for _i in range(3):
            self.Deadline._cron_process(self.today)
        self.assertIn(self.head_user, self._activities(dl).user_id)

    def test_teacher_gets_deadlines_too(self):
        self._contract_end(self.teacher, date(2027, 6, 30))
        self.assertEqual(len(self._deadline(self.teacher)), 1)

    def test_archiving_the_employee_cancels(self):
        self._contract_end(self.employee, self.today + timedelta(days=20))
        dl = self._deadline(self.employee)
        self.employee.action_archive()
        self.assertEqual(dl.state, "cancelled")
