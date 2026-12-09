# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisFinanceCase


@tagged("post_install", "-at_install")
class TestSteps(HisFinanceCase):
    def test_log_links_the_record(self):
        order = self._offer()
        line = self.env["his.purchase.step"].with_user(self.officer)._his_log("order_created", order)
        self.assertEqual((line.step, line.user_id, line.order_id), ("order_created", self.officer, order))

    def test_sudo_logs_nothing(self):
        self.assertFalse(self.env["his.purchase.step"].sudo()._his_log("order_created", self._offer()))

    def test_switch_off_logs_nothing(self):
        self.company.his_finance_confirms = False
        self.assertFalse(self.env["his.purchase.step"].with_user(self.officer)._his_log("order_created", self._offer()))

    def test_file_spans_request_order_bill_payment(self):
        order = self._confirmed()
        bill, payment = self._bill_and_pay(order)
        Step = self.env["his.purchase.step"].with_user(self.finance)
        logged = Step.browse()
        for record in (order, bill, payment):
            logged |= Step._his_log("bill_checked", record)
        file_steps = Step._his_file_steps(order)
        self.assertLessEqual(logged, file_steps)
        self.assertEqual(Step._his_file_steps(payment), file_steps)
        self.assertEqual(Step._his_file_steps(bill), file_steps)
        self.assertEqual(Step._his_file_steps(order._his_requests()), file_steps)

    def test_bill_without_order_is_its_own_file(self):
        bill = self._bill_without_order()
        Step = self.env["his.purchase.step"].with_user(self.finance)
        line = Step._his_log("bill_checked", bill)
        self.assertEqual(Step._his_file_steps(bill), line)

    def test_nobody_can_edit_or_delete(self):
        line = self.env["his.purchase.step"].with_user(self.finance)._his_log("order_created", self._offer())
        with self.assertRaises(AccessError):
            line.with_user(self.finance).write({"reason": "x"})
        with self.assertRaises(AccessError):
            line.with_user(self.finance).unlink()

    def test_finance_reads_the_log(self):
        line = self.env["his.purchase.step"].with_user(self.officer)._his_log("order_created", self._offer())
        self.assertEqual(line.with_user(self.finance).step, "order_created")

    def test_unreconciled_payment_joins_its_bill_file(self):
        # Odoo 18+ links a payment to its bill before any reconciliation
        bill = self._bill_without_order()
        payment = self.env["account.payment"].create(
            {
                "payment_type": "outbound",
                "partner_type": "supplier",
                "partner_id": bill.partner_id.id,
                "amount": 10,
                "invoice_ids": [(6, 0, bill.ids)],
            }
        )
        Step = self.env["his.purchase.step"].with_user(self.finance)
        line = Step._his_log("bill_checked", bill)
        self.assertIn(line, Step._his_file_steps(payment))
        self.assertEqual(Step._his_file_steps(bill), Step._his_file_steps(payment))
