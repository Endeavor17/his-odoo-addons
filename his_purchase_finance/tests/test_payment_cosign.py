# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import PROOF, HisFinanceCase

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
        with self.assertRaisesRegex(UserError, "co-signature threshold"):
            self._pay(bill)

    def test_instalments_still_need_cosign(self):
        _order, bill = self._bill_for(price=500_000)
        with self.assertRaisesRegex(UserError, "co-signature threshold"):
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
        with self.assertRaisesRegex(UserError, "co-signature threshold"):
            payment.with_user(self.finance_head).action_post()
        payment.with_user(self.director).action_his_cosign()
        payment.with_user(self.finance_head).action_post()
        self.assertEqual(payment.state, "in_process")

    def test_switch_off_accountant_pays(self):
        self.company.his_finance_confirms = False
        bill = self._bill_without_order()
        self._pay(bill, user=self.finance)
        self.assertTrue(bill.matched_payment_ids)

    # ------------------------------------------------------------------
    # Revue de la tache 4
    # ------------------------------------------------------------------

    def _bank(self):
        return self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.company.id)], limit=1
        )

    def _direct(self, amount, user=None, journal=None):
        payment = (
            self.env["account.payment"]
            .with_user(user or self.finance_head)
            .create(
                {
                    "payment_type": "outbound",
                    "partner_type": "supplier",
                    "partner_id": self.supplier_a.id,
                    "amount": amount,
                    "journal_id": (journal or self._bank()).id,
                    "his_bank_reference": "VIR 2026-0100",
                }
            )
        )
        self._attach(payment, "proof.pdf")
        return payment

    def _outstanding(self, payment, bill):
        return payment.move_id.line_ids.filtered(
            lambda line: (
                line.account_id == bill.line_ids.filtered("reconciled").account_id[:1]
                or line.account_id.account_type == "liability_payable"
            )
        )[:1]

    def test_rpc_cannot_forge_cosign(self):
        _order, bill = self._bill_for(price=500_000)
        with self.assertRaises(AccessError):
            bill.with_user(self.finance_head).write({"his_cosigned_by_id": self.director.id})

    def test_cosign_cleared_when_amount_changes(self):
        payment = self._direct(1_200_000)
        payment.with_user(self.director).action_his_cosign()
        payment.with_user(self.finance_head).amount = 5_000_000
        self.assertFalse(payment.his_cosigned_by_id)
        with self.assertRaisesRegex(UserError, "co-signature threshold"):
            payment.with_user(self.finance_head).action_post()

    def test_cosign_cleared_on_reset_to_draft(self):
        _order, bill = self._bill_for(price=500_000)
        bill.with_user(self.director).action_his_cosign()
        bill.with_user(self.finance2).button_draft()
        self.assertFalse(bill.his_cosigned_by_id)

    def test_reconciling_unlinked_payments_still_needs_cosign(self):
        _order, bill = self._bill_for(price=500_000)  # 1,190,000 incl. tax
        first, second = self._direct(600_000), self._direct(600_000)
        (first | second).with_user(self.finance_head).action_post()
        with self.assertRaisesRegex(UserError, "co-signature threshold"):
            bill.with_user(self.finance_head).js_assign_outstanding_line(self._outstanding(first, bill).id)

    def test_checker_cannot_settle_by_reconciling(self):
        bill = self._bill_without_order()
        bill.with_user(self.finance_head)._his_decide("release", "Monthly rent")
        payment = self._direct(1000)
        payment.with_user(self.finance_head).action_post()
        with self.assertRaisesRegex(UserError, BLOCKED):
            bill.with_user(self.finance2).js_assign_outstanding_line(self._outstanding(payment, bill).id)

    def test_grouped_large_payment_needs_cosign(self):
        _o1, bill1 = self._bill_for(price=252_000)  # about 600,000 incl. tax each
        _o2, bill2 = self._bill_for(price=252_000)
        wizard = (
            self.env["account.payment.register"]
            .with_user(self.finance_head)
            .with_context(active_model="account.move", active_ids=(bill1 | bill2).ids)
            .create(
                {"group_payment": True, "his_proof": PROOF, "his_proof_name": "v.pdf", "his_bank_reference": "VIR 1"}
            )
        )
        with self.assertRaisesRegex(UserError, "co-signature threshold"):
            wizard.action_create_payments()

    def test_separate_payments_log_their_own_bill(self):
        _o1, bill1 = self._bill_for()
        _o2, bill2 = self._bill_for()
        wizard = (
            self.env["account.payment.register"]
            .with_user(self.finance_head)
            .with_context(active_model="account.move", active_ids=(bill1 | bill2).ids)
            .create(
                {"group_payment": False, "his_proof": PROOF, "his_proof_name": "v.pdf", "his_bank_reference": "VIR 2"}
            )
        )
        wizard.action_create_payments()
        for bill in (bill1, bill2):
            lines = self._posted(bill)
            self.assertEqual(lines.move_id, bill)  # no line links a payment to a bill it did not pay
            self.assertEqual(lines.payment_id, bill.matched_payment_ids)

    def test_context_bill_list_is_not_trusted(self):
        bill = self._bill_without_order()
        bill.with_user(self.finance2)._his_decide("release", "Rent")
        bill.with_user(self.director).action_his_cosign()
        payment = self._direct(5_000_000)
        with self.assertRaisesRegex(UserError, "co-signature threshold"):
            payment.with_user(self.finance_head).with_context(his_paid_bills=bill.ids).action_post()

    def test_cosigner_cannot_post(self):
        self.director.group_ids |= self.env.ref("his_purchase_finance.group_finance_head")
        payment = self._direct(1_200_000, user=self.director)
        payment.with_user(self.director).action_his_cosign()
        with self.assertRaisesRegex(UserError, "another person posts"):
            payment.with_user(self.director).action_post()

    def test_accountant_pays_small_cash_supplier(self):
        cash = self.env["account.journal"].search(
            [("type", "=", "cash"), ("company_id", "=", self.company.id)], limit=1
        )
        payment = self._direct(5000, user=self.finance, journal=cash)
        payment.his_bank_reference = False
        payment.with_user(self.finance).action_post()
        self.assertNotEqual(payment.state, "draft")
