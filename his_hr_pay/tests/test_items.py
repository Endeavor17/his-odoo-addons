from odoo.exceptions import AccessError
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisPayCase


class TestItems(HisPayCase):
    def test_seeded_links(self):
        self.assertEqual(self.annual.his_pay_item_id, self.item("annual"))
        self.assertEqual(self.env.ref("his_hr_time.reason_family").his_pay_item_id, self.item("absence_unpaid"))
        self.assertEqual(self.env.ref("his_hr_time.reason_transport").his_pay_item_id, self.item("absence_paid"))
        self.assertEqual(self.item("overtime_200").overtime_rate, 2.0)

    def test_item_code_unique(self):
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError):
            self.env["his.hr.pay.item"].create({"code": "ANNUAL", "name": "Again"})
            self.env.flush_all()

    def test_only_payroll_edits_rubric(self):
        self.item("annual").with_user(self.payroll_user).rubric_code = "1100"
        with self.assertRaises(AccessError):
            self.item("annual").with_user(self.attendance_user).rubric_code = "1200"
