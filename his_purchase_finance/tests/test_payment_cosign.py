# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import HisFinanceCase

BLOCKED = "another person must do"


@tagged("post_install", "-at_install")
class TestPaymentCosign(HisFinanceCase):
    def _bill_for(self, price=9000):
        order = self._confirmed(self._offer(price=price))
        self._receive(order)
        return order, self._bill(order)

    def _pay(self, bill, user=None, **vals):
        return self._register(bill, user=user, **vals).action_create_payments()

    def _posted(self, bill):
        return self.env["his.purchase.step"]._his_file_steps(bill).filtered(lambda s: s.step == "payment_posted")

    def test_accountant_cannot_post_supplier_payment(self):
        _order, bill = self._bill_for()
        with self.assertRaisesRegex(UserError, "Finance Head"):
            self._pay(bill, user=self.finance)

    def test_finance_head_posts_payment(self):
        _order, bill = self._bill_for()
        self._pay(bill)
        self.assertEqual(self._posted(bill).user_id, self.finance_head)

    def test_large_bill_needs_cosign(self):
        _order, bill = self._bill_for(price=500_000)  # 1,000,000 excl. tax: above 1,000,000 incl. tax
        with self.assertRaisesRegex(UserError, "co-sign"):
            self._pay(bill)

    def test_instalments_still_need_cosign(self):
        _order, bill = self._bill_for(price=500_000)
        with self.assertRaisesRegex(UserError, "co-sign"):
            self._pay(bill, amount=600_000)

    def test_cosign_waives_order_validated_pair(self):
        _order, bill = self._bill_for(price=500_000)  # the Finance Head confirmed the order
        bill.with_user(self.director).action_his_cosign()
        self._pay(bill)
        self.assertEqual(self._posted(bill).user_id, self.finance_head)
        cosigned = self.env["his.purchase.step"]._his_file_steps(bill).filtered(lambda s: s.step == "payment_cosigned")
        self.assertEqual(cosigned.user_id, self.director)

    def test_finance_head_who_validated_needs_cosign_even_below_threshold(self):
        order = self._offer()
        self._send(order)
        order.with_user(self.finance_head).button_confirm()
        order.with_user(self.manager).button_approve()
        self._receive(order)
        bill = self._bill(order)
        with self.assertRaisesRegex(UserError, BLOCKED):
            self._pay(bill)
        bill.with_user(self.director).action_his_cosign()  # optional co-signature unblocks
        self._pay(bill)
        self.assertEqual(self._posted(bill).user_id, self.finance_head)

    def test_checker_cannot_pay(self):
        order = self._confirmed()
        self._receive(order)
        bill = self._bill(order, post=False)
        bill.with_user(self.finance_head).action_post()  # the Finance Head checks the bill
        bill.with_user(self.director).action_his_cosign()
        with self.assertRaisesRegex(UserError, BLOCKED):
            self._pay(bill)

    def test_bill_without_order_checker_cannot_pay(self):
        bill = self._bill_without_order()
        bill.with_user(self.finance_head)._his_decide("release", "Monthly rent, contract on file")
        with self.assertRaisesRegex(UserError, BLOCKED):
            self._pay(bill)

    def test_director_who_approved_may_cosign(self):
        _order, bill = self._bill_for(price=500_000)  # the Director approved the quote
        bill.with_user(self.director).action_his_cosign()
        self.assertEqual(bill.his_cosigned_by_id, self.director)

    def test_only_director_cosigns(self):
        _order, bill = self._bill_for()
        with self.assertRaises(UserError):
            bill.with_user(self.finance_head).action_his_cosign()

    def test_direct_payment_needs_cosign_above_threshold(self):
        payment = (
            self.env["account.payment"]
            .with_user(self.finance_head)
            .create(
                {
                    "payment_type": "outbound",
                    "partner_type": "supplier",
                    "partner_id": self.supplier_a.id,
                    "amount": 1_200_000,
                    "journal_id": self.env["account.journal"]
                    .search([("type", "=", "bank"), ("company_id", "=", self.company.id)], limit=1)
                    .id,
                    "his_bank_reference": "VIR 2026-0099",
                }
            )
        )
        self._attach(payment, "proof.pdf")
        with self.assertRaisesRegex(UserError, "co-sign"):
            payment.with_user(self.finance_head).action_post()
        payment.with_user(self.director).action_his_cosign()
        payment.with_user(self.finance_head).action_post()
        self.assertEqual(payment.state, "in_process")

    def test_switch_off_accountant_pays(self):
        self.company.his_finance_confirms = False
        bill = self._bill_without_order()
        self._pay(bill, user=self.finance)
        self.assertTrue(bill.matched_payment_ids)
