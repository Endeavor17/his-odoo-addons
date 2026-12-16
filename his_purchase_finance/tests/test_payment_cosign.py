# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from odoo import fields
from odoo.addons.his_access_base.tests.common import before_the_pairs
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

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
        with before_the_pairs():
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

    # ------------------------------------------------------------------
    # La grille s'applique au changement d'etat, quel que soit le bouton
    # ------------------------------------------------------------------

    def _assert_not_posted(self, payment):
        self.env.invalidate_all()
        self.assertNotEqual(payment.move_id.state, "posted")
        self.assertFalse(self.env["his.purchase.step"].sudo().search([("payment_id", "=", payment.id)]))

    def test_payment_only_leaves_draft_through_the_grid(self):
        payment = self._direct(1000, user=self.finance2)  # accountant, not Finance Head
        with self.assertRaisesRegex(UserError, "Finance Head"):
            payment.with_user(self.finance2).action_validate()
        with self.assertRaisesRegex(UserError, "Finance Head"):
            payment.with_user(self.finance2).write({"state": "paid"})
        self.assertEqual(payment.state, "draft")
        self._assert_not_posted(payment)

    def test_payment_is_created_as_a_draft(self):
        vals = {
            "payment_type": "outbound",
            "partner_type": "supplier",
            "partner_id": self.supplier_a.id,
            "amount": 1000,
            "journal_id": self._bank().id,
        }
        Payment = self.env["account.payment"].with_user(self.finance2)
        with self.assertRaisesRegex(UserError, "as a draft|posted payment"):
            Payment.create({**vals, "state": "paid"})
        with self.assertRaisesRegex(UserError, "as a draft|posted payment"):
            Payment.with_context(default_state="paid").create(vals)

    def test_terms_do_not_change_while_posting(self):
        payment = self._direct(1000)
        with self.assertRaisesRegex(UserError, "before posting"):
            payment.with_user(self.finance_head).write({"state": "paid", "amount": 5_000_000})
        self._assert_not_posted(payment)

    def test_payment_entry_is_posted_through_the_grid(self):
        payment = self._direct(1000)
        payment.with_user(self.finance_head).action_post()
        payment.with_user(self.finance_head).action_draft()  # the entry is kept, in draft
        entry = payment.move_id
        self.assertEqual(entry.state, "draft")
        with self.assertRaisesRegex(UserError, "Finance Head"):
            entry.with_user(self.finance2).action_post()
        with self.assertRaisesRegex(UserError, "Finance Head"):
            entry.with_user(self.finance2).write({"state": "posted"})
        entry.with_user(self.finance_head).action_post()
        self.assertEqual(entry.state, "posted")
        logged = self.env["his.purchase.step"].sudo().search([("payment_id", "=", payment.id)])
        self.assertEqual(len(logged), 2, "one line each time the payment is posted")

    def test_payment_entry_is_never_posted_by_the_cron(self):
        payment = self._direct(1000)
        payment.with_user(self.finance_head).action_post()
        payment.with_user(self.finance_head).action_draft()
        payment.move_id.with_user(self.finance2).write({"auto_post": "at_date"})
        with self.assertRaisesRegex(UserError, "Confirm"):
            payment.move_id.sudo()._post()

    def test_accountant_does_not_undo_a_bank_payment(self):
        payment = self._direct(1000)
        payment.with_user(self.finance_head).action_post()
        for undo in (payment.with_user(self.finance2).action_draft, payment.with_user(self.finance2).action_cancel):
            with self.assertRaisesRegex(UserError, "Finance Head"):
                undo()
        with self.assertRaisesRegex(UserError, "Finance Head"):
            payment.move_id.with_user(self.finance2).button_draft()
        self.assertEqual(payment.move_id.state, "posted")

    def test_wizard_posts_a_payment_with_a_write_off(self):
        _order, bill = self._bill_for()
        account = self.env["account.account"].search(
            [("account_type", "=", "expense"), ("company_ids", "in", self.company.ids)], limit=1
        )
        vals = {
            "amount": bill.amount_total - 10,
            "payment_difference_handling": "reconcile",
            "writeoff_account_id": account.id,
        }
        with self.assertRaisesRegex(UserError, "Finance Head"):
            self._pay(bill, user=self.finance2, **vals)
        self._pay(bill, **vals)
        self.assertEqual(bill.payment_state, "paid")
        self.assertEqual(len(self._posted(bill)), 1)

    def test_billing_clerk_does_not_pay_a_supplier_in_cash(self):
        clerk = new_test_user(self.env, login="his_clerk_cash", groups="base.group_user,account.group_account_invoice")
        cash = self.env["account.journal"].search(
            [("type", "=", "cash"), ("company_id", "=", self.company.id)], limit=1
        )
        payment = self._direct(1000, user=clerk, journal=cash)
        with self.assertRaisesRegex(UserError, "Only Finance"):
            payment.with_user(clerk).action_post()

    def test_supplier_payment_typed_customer_follows_the_grid(self):
        payment = self._direct(1000, user=self.finance2)
        payable = payment.destination_account_id
        self.assertEqual(payable.account_type, "liability_payable")
        payment.with_user(self.finance2).partner_type = "customer"
        payment.with_user(self.finance2).destination_account_id = payable
        with self.assertRaisesRegex(UserError, "Finance Head"):
            payment.with_user(self.finance2).action_post()
        self.supplier_a.sudo().supplier_rank = 1
        payment.with_user(self.finance2).destination_account_id = self.supplier_a.property_account_receivable_id
        with self.assertRaisesRegex(UserError, "Finance Head"):
            payment.with_user(self.finance2).action_post()

    def test_customer_refund_is_not_a_supplier_payment(self):
        customer = self.env["res.partner"].create({"name": "Student"})
        payment = (
            self.env["account.payment"]
            .with_user(self.finance2)
            .create(
                {
                    "payment_type": "outbound",
                    "partner_type": "customer",
                    "partner_id": customer.id,
                    "amount": 1000,
                    "journal_id": self._bank().id,
                }
            )
        )
        payment.action_post()
        self.assertEqual(payment.move_id.state, "posted")

    def test_bank_account_of_another_partner_refused(self):
        Bank = self.env["res.partner.bank"].with_user(self.finance)
        other = Bank.create({"acc_number": "00799999000123456789", "partner_id": self.supplier_b.id})
        other.with_user(self.finance2).allow_out_payment = True
        payment = self._direct(1000)
        payment.with_user(self.finance_head).partner_bank_id = other
        with self.assertRaisesRegex(UserError, "does not belong"):
            payment.with_user(self.finance_head).action_post()
        own = Bank.create({"acc_number": "00799999000123450000", "partner_id": self.supplier_a.id})
        own.with_user(self.finance2).allow_out_payment = True
        payment.with_user(self.finance_head).partner_bank_id = own
        payment.with_user(self.finance_head).action_post()
        self.assertEqual(payment.move_id.state, "posted")

    def test_grid_follows_the_company_of_the_payment(self):
        payment = self._direct(1000, user=self.finance2)
        other = self.env["res.company"].create({"name": "Other company", "his_finance_confirms": False})
        self.finance2.company_ids |= other
        elsewhere = payment.with_user(self.finance2).with_context(allowed_company_ids=[other.id, self.company.id])
        with self.assertRaisesRegex(UserError, "Finance Head"):
            elsewhere.action_post()

    # ------------------------------------------------------------------
    # Le paiement et son ecriture restent lies, et disent la meme chose
    # ------------------------------------------------------------------

    def _journal(self, kind):
        return self.env["account.journal"].search([("type", "=", kind), ("company_id", "=", self.company.id)], limit=1)

    def _vals(self, **vals):
        return {
            "payment_type": "outbound",
            "partner_type": "supplier",
            "partner_id": self.supplier_a.id,
            "amount": 1000,
            "journal_id": self._bank().id,
            **vals,
        }

    def _with_draft_entry(self, **vals):
        """Un paiement dont l'ecriture existe deja, en brouillon."""
        payment = (
            self.env["account.payment"].with_user(self.finance2).create(self._vals(write_off_line_vals=[], **vals))
        )
        self._attach(payment, "proof.pdf")
        self.assertEqual(payment.move_id.state, "draft")
        return payment

    def test_payment_and_entry_are_not_separated(self):
        payment = self._with_draft_entry()
        with self.assertRaisesRegex(UserError, "journal entry of a payment"):
            payment.move_id.with_user(self.finance2).write({"origin_payment_id": False})
        with self.assertRaisesRegex(UserError, "created as a draft"):
            payment.with_user(self.finance2).write({"move_id": False})
        entry = (
            self.env["account.move"]
            .with_user(self.finance2)
            .create({"move_type": "entry", "journal_id": self._bank().id})
        )
        with self.assertRaisesRegex(UserError, "created as a draft"):
            self.env["account.payment"].with_user(self.finance2).create(self._vals(move_id=entry.id))
        with self.assertRaisesRegex(UserError, "journal entry of a payment"):
            self.env["account.move"].with_user(self.finance2).create(
                {"move_type": "entry", "journal_id": self._bank().id, "origin_payment_id": payment.id}
            )

    def test_posted_payment_keeps_its_terms(self):
        payment = self._direct(1000)
        payment.with_user(self.finance_head).action_post()
        for vals in ({"amount": 99_999}, {"partner_id": self.supplier_b.id}, {"partner_type": "customer"}):
            with self.subTest(vals), self.assertRaisesRegex(UserError, "posted payment"):
                payment.with_user(self.finance2).write(vals)

    def test_inbound_payment_is_not_turned_around_while_posting(self):
        payment = self.env["account.payment"].with_user(self.finance2).create(self._vals(payment_type="inbound"))
        with self.assertRaisesRegex(UserError, "before posting"):
            payment.with_user(self.finance2).write({"state": "in_process", "payment_type": "outbound"})

    def test_cosign_is_not_a_context_default(self):
        forged = {"default_his_cosigned_by_id": self.director.id, "default_his_cosigned_on": "2026-12-16 10:00:00"}
        with self.assertRaises(AccessError):
            self.env["account.payment"].with_user(self.finance_head).with_context(**forged).create(self._vals())
        with self.assertRaises(AccessError):
            self.env["account.move"].with_user(self.finance2).with_context(**forged).create(
                {"move_type": "in_invoice", "partner_id": self.supplier_a.id}
            )

    def test_known_supplier_typed_customer_follows_the_grid(self):
        self.supplier_a.sudo().supplier_rank = 0  # validated, never billed yet
        payment = self.env["account.payment"].with_user(self.finance2).create(self._vals(partner_type="customer"))
        self._attach(payment, "proof.pdf")
        with self.assertRaisesRegex(UserError, "Finance Head"):
            payment.with_user(self.finance2).action_post()

    def test_payment_to_a_supplier_account_without_partner(self):
        bank = self.env["res.partner.bank"].create(
            {"acc_number": "00799999000777777777", "partner_id": self.supplier_a.id}
        )
        payment = (
            self.env["account.payment"]
            .with_user(self.finance2)
            .create(self._vals(partner_type="customer", partner_id=False))
        )
        payment.with_user(self.finance2).partner_bank_id = bank
        self._attach(payment, "proof.pdf")
        with self.assertRaises(UserError):
            payment.with_user(self.finance2).action_post()
        nobody = self.env["account.payment"].with_user(self.finance_head).create(self._vals(partner_id=False))
        self._attach(nobody, "proof.pdf")
        with self.assertRaisesRegex(UserError, "Choose the supplier"):
            nobody.with_user(self.finance_head).action_post()

    def test_forced_balance_does_not_lower_the_amount(self):
        euro = self.env.ref("base.EUR")
        euro.active = True
        self.env["res.currency.rate"].create(
            {"currency_id": euro.id, "company_id": self.company.id, "name": "2020-01-01", "rate": 0.01}
        )
        terms = {"amount": 50_000, "currency_id": euro.id, "force_balance": 1}  # 5,000,000 DA
        payment = self._with_draft_entry(journal_id=self._journal("cash").id, **terms)
        with self.assertRaisesRegex(UserError, "15-153"):
            payment.with_user(self.finance2).action_post()
        payment = self._with_draft_entry(**terms)
        with self.assertRaisesRegex(UserError, "co-signature threshold"):
            payment.with_user(self.finance_head).action_post()

    def test_cash_payment_entry_stays_on_the_cash_box(self):
        cash, bank = self._journal("cash"), self._bank()
        payment = self._with_draft_entry(journal_id=cash.id)
        payable = payment.move_id.line_ids.filtered(lambda line: line.account_id.account_type == "liability_payable")
        payable.with_user(self.finance2).partner_id = self.supplier_b
        with self.assertRaisesRegex(UserError, "does not match"):
            payment.with_user(self.finance2).action_post()
        other = self._direct(1000, user=self.finance2, journal=cash)
        other.with_user(self.finance2).outstanding_account_id = bank.default_account_id
        with self.assertRaisesRegex(UserError, "does not match"):
            other.with_user(self.finance2).action_post()

    def test_write_off_does_not_take_the_money_from_the_bank(self):
        bill = self._bill_without_order()
        bill.with_user(self.finance)._his_decide("release", "Rent")
        cash, bank = self._journal("cash"), self._bank()
        vals = {"amount": 1, "payment_difference_handling": "reconcile", "his_bank_reference": False}
        with self.assertRaisesRegex(UserError, "does not match"):
            self._pay(
                bill, user=self.finance2, journal_id=cash.id, writeoff_account_id=bank.default_account_id.id, **vals
            )

    def test_draft_entry_keeps_the_cash_account(self):
        payment = self._with_draft_entry(journal_id=self._journal("cash").id)
        liquidity = payment._seek_for_lines()[0]
        liquidity.with_user(self.finance2).account_id = self._bank().default_account_id
        with self.assertRaisesRegex(UserError, "does not match"):
            payment.move_id.with_user(self.finance2).action_post()
        self._assert_not_posted(payment)

    def test_cash_payment_when_the_bank_uses_the_standard_outstanding_account(self):
        cash, bank = self._journal("cash"), self._bank()
        payment = self._direct(1000, user=self.finance2, journal=cash)
        bank.outbound_payment_method_line_ids.payment_account_id = payment.outstanding_account_id
        payment.with_user(self.finance2).action_post()
        self.assertEqual(payment.move_id.state, "posted")

    def test_customer_refund_entry_does_not_pay_a_supplier(self):
        student = self.env["res.partner"].create({"name": "Student"})
        refund = self._with_draft_entry(partner_type="customer", partner_id=student.id)
        line = refund._seek_for_lines()[1]
        line.with_user(self.finance2).write(
            {
                "partner_id": self.supplier_b.id,
                "account_id": self.supplier_b.property_account_payable_id.id,
            }
        )
        with self.assertRaisesRegex(UserError, "does not match"):
            refund.move_id.with_user(self.finance2).action_post()

    # ------------------------------------------------------------------
    # Regler une facture sans paiement
    # ------------------------------------------------------------------

    def _manual_entry(self, bill, user=None):
        payable = bill.line_ids.filtered(lambda line: line.account_id.account_type == "liability_payable")
        bank = self._bank()
        amount = abs(sum(payable.mapped("balance")))
        line = {"account_id": payable.account_id.id, "partner_id": bill.partner_id.id, "debit": amount}
        entry = (
            self.env["account.move"]
            .with_user(user or self.finance2)
            .create(
                {
                    "move_type": "entry",
                    "journal_id": bank.id,
                    "line_ids": [(0, 0, line), (0, 0, {"account_id": bank.default_account_id.id, "credit": amount})],
                }
            )
        )
        entry.action_post()
        return payable | entry.line_ids.filtered("debit")

    def test_manual_entry_settles_a_bill_like_a_payment(self):
        _order, bill = self._bill_for()
        lines = self._manual_entry(bill)
        for user in (self.finance, self.finance2):
            with self.subTest(user.login), self.assertRaisesRegex(UserError, "Finance Head"), self.cr.savepoint():
                lines.with_user(user).reconcile()
        lines.with_user(self.finance_head).reconcile()
        self.assertIn(bill.payment_state, ("paid", "in_payment"))
        self.assertEqual(self._posted(bill).user_id, self.finance_head)

    def test_manual_entry_keeps_the_pairs_and_the_cosign(self):
        bill = self._bill_without_order()
        bill.with_user(self.finance_head)._his_decide("release", "Monthly rent")
        with self.assertRaisesRegex(UserError, BLOCKED), self.cr.savepoint():
            self._manual_entry(bill).with_user(self.finance_head).reconcile()
        _order, large = self._bill_for(price=500_000)
        lines = self._manual_entry(large)
        with self.assertRaisesRegex(UserError, "co-signature threshold"), self.cr.savepoint():
            lines.with_user(self.finance_head).reconcile()
        large.with_user(self.director).action_his_cosign()
        lines.with_user(self.finance_head).reconcile()
        self.assertTrue(self._posted(large))

    def test_foreign_bill_is_paid_with_its_exchange_difference(self):
        euro = self.env.ref("base.EUR")
        euro.active = True
        today = fields.Date.today()
        rates = {today - timedelta(days=30): 150, today: 160}
        self.env["res.currency.rate"].create(
            [
                {"name": day, "inverse_company_rate": rate, "currency_id": euro.id, "company_id": self.company.id}
                for day, rate in rates.items()
            ]
        )
        bill = self._bill_without_order(post=False)
        bill.write({"currency_id": euro.id, "invoice_date": min(rates), "date": min(rates)})
        bill.action_post()
        bill.with_user(self.finance2)._his_decide("release", "Licence")
        self._register(bill, currency_id=euro.id, payment_date=today).action_create_payments()
        self.assertIn(bill.payment_state, ("paid", "in_payment"))
        self.assertTrue(bill.line_ids.matched_debit_ids.exchange_move_id)
        self.assertEqual(len(self._posted(bill)), 1)

    def test_refund_settles_a_bill_without_the_finance_head(self):
        _order, bill = self._bill_for()
        refund = self._bill(_order, move_type="in_refund")
        payable = (bill | refund).line_ids.filtered(lambda line: line.account_id.account_type == "liability_payable")
        payable.with_user(self.finance2).reconcile()
        self.assertFalse(self._posted(bill))

    def test_draft_bill_is_not_settled(self):
        bill = self._bill_without_order(post=False)
        with self.assertRaisesRegex(UserError, "validate or release"), self.cr.savepoint():
            self._manual_entry(bill, self.finance2).with_user(self.finance2).reconcile()
        with self.assertRaisesRegex(UserError, "validate or release"), self.cr.savepoint():
            self._manual_entry(bill, self.finance2).with_user(self.finance_head).reconcile()

    def _partial(self, lines, user):
        debit, credit = lines.filtered("debit"), lines.filtered("credit")
        amount = debit.debit
        return (
            self.env["account.partial.reconcile"]
            .with_user(user)
            .create(
                {
                    "debit_move_id": debit.id,
                    "credit_move_id": credit.id,
                    "amount": amount,
                    "debit_amount_currency": amount,
                    "credit_amount_currency": amount,
                }
            )
        )

    def test_partials_follow_the_same_rules(self):
        clerk = new_test_user(self.env, login="his_clerk2", groups="base.group_user,account.group_account_invoice")
        held = self._bill_without_order()
        with self.assertRaisesRegex(UserError, "validate or release"), self.cr.savepoint():
            self._partial(self._manual_entry(held), self.finance_head)
        _order, bill = self._bill_for()
        lines = self._manual_entry(bill)
        for user in (clerk, self.finance2):
            with self.subTest(user.login), self.assertRaisesRegex(UserError, "Finance Head"), self.cr.savepoint():
                self._partial(lines, user)
        partial = self._partial(lines, self.finance_head)
        self.assertEqual(self._posted(bill).user_id, self.finance_head)
        with self.assertRaises(UserError), self.cr.savepoint():
            partial.with_user(self.finance2).write({"amount": 1})
        with self.assertRaisesRegex(UserError, "Only Finance"), self.cr.savepoint():
            bill.with_user(clerk).js_remove_outstanding_partial(partial.id)
        bill.with_user(self.finance2).js_remove_outstanding_partial(partial.id)
        self.assertFalse(partial.exists())

    def test_held_bill_is_not_settled_by_other_doors(self):
        held = self._bill_without_order()
        lines = self._manual_entry(held).with_user(self.finance_head)
        payable = lines.filtered("credit")
        with self.assertRaisesRegex(UserError, "validate or release"), self.cr.savepoint():
            payable.write({"reconciled_lines_ids": [(6, 0, lines.filtered("debit").ids)]})
        bill = self._bill_without_order(post=False)
        entry = self._manual_entry(bill).filtered("debit")
        payable = bill.line_ids.filtered(lambda line: line.account_id.account_type == "liability_payable")
        with self.assertRaisesRegex(UserError, "validate or release"), self.cr.savepoint():
            (entry | payable).sudo().write({"matching_number": "I42"})
            bill.with_user(self.finance2).action_post()

    def test_draft_payment_is_not_matched(self):
        _order, bill = self._bill_for(price=500_000)  # 1,190,000 incl. tax
        payable = bill.line_ids.filtered(lambda line: line.account_id.account_type == "liability_payable")
        payment = self._with_draft_entry(amount=600_000, force_balance=600_000)
        self.assertEqual(payment.move_id.state, "draft")
        with self.assertRaisesRegex(UserError, "Confirm the payment"), self.cr.savepoint():
            (payable | self._outstanding(payment, bill)).with_user(self.finance_head).reconcile()
        with self.assertRaises(UserError) as caught, self.cr.savepoint():
            draft = self._bill_without_order(post=False)
            self._manual_entry(draft).with_user(self.finance_head).reconcile()
        self.assertNotIn("False", str(caught.exception))
