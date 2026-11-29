import base64
from datetime import timedelta

from odoo import fields
from odoo.addons.his_hr_dossier.tests.common import HisHrCase
from odoo.exceptions import UserError


class TestCnas(HisHrCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.today()
        cls.Cnas = cls.env["his.hr.cnas.reduction"]

    def _filing(self, cnas):
        return self.env["his.hr.deadline"].search(
            [("res_model", "=", cnas._name), ("res_id", "=", cnas.id), ("kind", "=", "cnas_filing")]
        )

    def test_open_sets_filing_deadline_ten_days(self):
        cnas = self.Cnas._his_open_for(self.employee, self.today)
        self.assertEqual(cnas.filing_due, self.today + timedelta(days=10))
        self.assertEqual(self._filing(cnas).date, cnas.filing_due)
        self.assertEqual(self._filing(cnas).state, "open")

    def test_open_twice_is_idempotent(self):
        first = self.Cnas._his_open_for(self.employee, self.today)
        self.assertEqual(self.Cnas._his_open_for(self.employee, self.today), first)

    def test_filed_closes_filing_deadline(self):
        cnas = self.Cnas._his_open_for(self.employee, self.today)
        cnas.action_filed()
        self.assertEqual(cnas.state, "filed")
        self.assertEqual(self._filing(cnas).state, "done")

    def test_granted_needs_decision_and_end(self):
        cnas = self.Cnas._his_open_for(self.employee, self.today)
        cnas.action_filed()
        with self.assertRaises(UserError):
            cnas.action_granted()

    def test_granted_informs_payroll_and_adds_end_deadline(self):
        cnas = self.Cnas._his_open_for(self.employee, self.today)
        cnas.action_filed()
        cnas.write({"decision_file": base64.b64encode(b"decision"), "reduction_end": self.today + timedelta(days=365)})
        cnas.action_granted()
        self.assertEqual(cnas.state, "granted")
        self.assertIn(self.payroll_user, cnas.activity_ids.user_id)
        end = self.env["his.hr.deadline"].search(
            [("res_model", "=", cnas._name), ("res_id", "=", cnas.id), ("kind", "=", "cnas_end")]
        )
        self.assertEqual(end.date, self.today + timedelta(days=365))

    def test_refused_needs_decision(self):
        cnas = self.Cnas._his_open_for(self.employee, self.today)
        cnas.action_filed()
        with self.assertRaises(UserError):
            cnas.action_refused()

    def test_pending_reminder_period(self):
        cnas = self.Cnas._his_open_for(self.employee, self.today)
        cnas.action_filed()

        def count():
            return len(cnas.activity_ids.filtered(lambda a: a.user_id == self.admin_user))

        self.Cnas._cron_remind_pending(self.today)
        self.assertEqual(count(), 1)
        self.Cnas._cron_remind_pending(self.today + timedelta(days=5))
        self.assertEqual(count(), 1)
        self.Cnas._cron_remind_pending(self.today + timedelta(days=15))
        self.assertEqual(count(), 2)
