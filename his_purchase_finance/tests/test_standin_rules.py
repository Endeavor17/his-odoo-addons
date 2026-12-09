# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import HisFinanceCase

DESIGNATION = base64.b64encode(b"%PDF designation")


@tagged("post_install", "-at_install")
class TestStandinRules(HisFinanceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        head_role = cls.env["his.role"].create(
            {
                "name": "Finance Head (test)",
                "group_ids": [(6, 0, cls.env.ref("his_purchase_finance.group_finance_head").ids)],
            }
        )
        cls.head_job = cls.env["hr.job"].create({"name": "Head of Finance (test)", "role_ids": [(6, 0, head_role.ids)]})
        cls.env["hr.employee"].create(
            {"name": "Head of Finance", "user_id": cls.finance_head.id, "job_id": cls.head_job.id}
        )
        cls.env["hr.employee"].create({"name": "Rania Accountant", "user_id": cls.finance2.id})

    def _standin(self, holder, standin):
        today = fields.Date.today()
        return self.env["his.standin"].create(
            {
                "holder_id": holder.id,
                "standin_id": standin.id,
                "date_from": today,
                "date_to": today,
                "designation": DESIGNATION,
                "designation_name": "designation.pdf",
            }
        )

    def _released_bill(self):
        bill = self._bill_without_order()
        bill.with_user(self.finance2)._his_decide("release", "Monthly rent")
        return bill

    def test_standin_logged_on_step(self):
        self._standin(self.finance_head, self.officer).action_activate()
        bill = self._released_bill()
        self._register(bill, user=self.officer).action_create_payments()
        line = self.env["his.purchase.step"]._his_file_steps(bill).filtered(lambda s: s.step == "payment_posted")
        self.assertEqual(line.user_id, self.officer)
        self.assertEqual(line.standin_for_id, self.finance_head)
        self.assertTrue(line.standin_id)

    def test_own_right_is_not_a_standin_step(self):
        self._standin(self.finance_head, self.officer).action_activate()
        order = self._offer()
        self._send(order)  # the officer sends with his own Purchase right
        line = self.env["his.purchase.step"]._his_file_steps(order).filtered(lambda s: s.step == "order_created")
        self.assertFalse(line.standin_id)

    def test_standin_cannot_do_two_steps(self):
        order = self._confirmed()  # the officer created it
        self._receive(order)
        bill = self._bill(order)
        self._standin(self.finance_head, self.officer).action_activate()
        with self.assertRaisesRegex(UserError, "stand-in"):
            self._register(bill, user=self.officer).action_create_payments()

    def test_finance_never_stands_in_for_purchasing(self):
        buyer_role = self.env["his.role"].create(
            {"name": "Buyer (test)", "group_ids": [(6, 0, self.env.ref("purchase.group_purchase_user").ids)]}
        )
        self.officer_job.role_ids = buyer_role
        with self.assertRaises(UserError):
            self._standin(self.officer, self.finance2)

    def test_filter_done_by_standins(self):
        self._standin(self.finance_head, self.officer).action_activate()
        bill = self._released_bill()
        self._register(bill, user=self.officer).action_create_payments()
        found = self.env["his.purchase.step"].search([("standin_id", "!=", False), ("move_id", "=", bill.id)])
        self.assertEqual(found.step, "payment_posted")
