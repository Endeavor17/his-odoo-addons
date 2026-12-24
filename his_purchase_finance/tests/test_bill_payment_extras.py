# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .test_bill_check import TestBillCheck


@tagged("post_install", "-at_install")
class TestBillPaymentExtras(TestBillCheck):
    """Original papier (7.3), TVA non deductible en especes (8.2), reference du paiement (8.3)."""

    def _journal(self, journal_type):
        return self.env["account.journal"].search(
            [("type", "=", journal_type), ("company_id", "=", self.company.id)], limit=1
        )

    def test_original_default_missing_and_filter(self):
        bill = self._bill(self._received_order())
        self.assertEqual(bill.his_original_state, "missing")
        missing = self.env["account.move"].search([("his_original_state", "=", "missing")])
        self.assertIn(bill, missing)
        bill.with_user(self.finance).write(
            {"his_original_state": "compliant", "his_original_holder_id": self.finance.id}
        )
        self.assertEqual(bill.his_original_state, "compliant")
        with self.assertRaises(AccessError):
            bill.with_user(self.officer).write({"his_original_state": "not_compliant"})

    def test_cash_refused_on_big_bill(self):
        order = self._offer(price=500000)  # 2 x 500 000 HT = 1 190 000 TTC
        self._confirmed(order)
        self._receive(order)
        bill = self._bill(order)
        self.assertGreater(abs(bill.amount_total_signed), 1_000_000)
        bank = self._register(bill, journal_id=self._journal("bank").id)
        self.assertFalse(bank.his_cash_vat_warning)
        cash = self._register(bill, journal_id=self._journal("cash").id, his_bank_reference=False)
        self.assertIn("15-153", cash.his_cash_vat_warning)
        # bloquant, meme pour une partie de la facture
        partial = self._register(bill, journal_id=self._journal("cash").id, his_bank_reference=False, amount=1000)
        for wizard in (cash, partial):
            with self.assertRaisesRegex(UserError, "15-153"):
                wizard._create_payments()
        self.assertEqual(bill.payment_state, "not_paid")

    def test_direct_cash_payment_refused(self):
        bill = self._bill(self._received_order())
        payment = (
            self.env["account.payment"]
            .with_user(self.finance)
            .create(
                {
                    "payment_type": "outbound",
                    "partner_type": "supplier",
                    "partner_id": bill.partner_id.id,
                    "journal_id": self._journal("cash").id,
                    "amount": 1_000_000,
                }
            )
        )
        with self.assertRaisesRegex(UserError, "15-153"):
            payment.action_post()

    def test_small_cash_payment_no_warning(self):
        bill = self._bill(self._received_order())  # 2 x 9 000 HT
        cash = self._register(bill, journal_id=self._journal("cash").id, his_bank_reference=False)
        self.assertFalse(cash.his_cash_vat_warning)

    def test_bank_reference_required(self):
        bill = self._bill(self._received_order())
        with self.assertRaisesRegex(UserError, "reference"):
            self._register(bill, journal_id=self._journal("bank").id, his_bank_reference=False)._create_payments()
        self._register(bill, journal_id=self._journal("bank").id, his_bank_reference="CHQ 004512")._create_payments()
        payment = self.env["account.payment"].search(
            [("partner_id", "=", bill.partner_id.id)], order="id desc", limit=1
        )
        self.assertEqual(payment.his_bank_reference, "CHQ 004512")

    def test_buyer_told_when_bill_is_paid(self):
        """L'acheteur est prevenu sur la commande, une fois, et seulement quand le paiement est valide."""
        order = self._received_order()
        bill = self._bill(order)
        told = self.env["mail.message"].search([("model", "=", "purchase.order"), ("res_id", "=", order.id)])
        self._register(bill).action_create_payments()
        new = self.env["mail.message"].search([("model", "=", "purchase.order"), ("res_id", "=", order.id)]) - told
        paid = new.filtered(lambda m: bill.name in (m.body or ""))
        self.assertEqual(len(paid), 1)
        self.assertIn(self.officer.partner_id, paid.partner_ids)
        self.assertEqual(paid.author_id, self.finance_head.partner_id)
        self.assertTrue(paid.with_user(self.officer).body)
