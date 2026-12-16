# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from .common import PROOF, HisFinanceCase


@tagged("post_install", "-at_install")
class TestBillCheck(HisFinanceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.repair = cls.env["product.product"].create(
            {"name": "Printer repair", "type": "service", "purchase_ok": True}
        )

    # ------------------------------------------------------------------

    def test_clean_bill_validated(self):
        bill = self._bill(self._received_order())
        self.assertEqual(bill.his_check_state, "validated")
        self.assertTrue(bill.his_first_check_clean)
        self.assertNotEqual(bill.payment_state, "blocked")

    def test_price_mismatch_held(self):
        bill = self._bill(self._received_order(), price=9100)
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("ordered at", bill.his_check_reason)
        self.assertEqual(bill.payment_state, "blocked")
        self.assertFalse(bill.his_first_check_clean)

    def test_tax_mismatch_held(self):
        order = self._received_order()
        bill = self._bill(order, post=False)
        other_tax = self.env["account.tax"].create({"name": "VAT 9 test", "amount": 9, "type_tax_use": "purchase"})
        bill.invoice_line_ids.tax_ids = other_tax
        bill.action_post()
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("taxes differ", bill.his_check_reason)

    def test_over_receipt_held(self):
        order = self._confirmed()
        bill = self._bill(order)  # rien recu
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("received", bill.his_check_reason)

    def test_unlinked_line_held(self):
        bill = self._bill(self._received_order(), extra_line=True)
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("not on the purchase order", bill.his_check_reason)

    def test_bill_without_order_on_hold(self):
        bill = self._bill_without_order()
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("No purchase order", bill.his_check_reason)
        self.assertEqual(bill.payment_state, "blocked")
        bill.with_user(self.finance)._his_decide("release", "Monthly rent, lease 2026")
        self.assertEqual(bill.his_check_state, "validated")
        self.assertNotEqual(bill.payment_state, "blocked")

    def test_refund_without_order_not_checked(self):
        refund = self._bill_without_order(move_type="in_refund")
        self.assertFalse(refund.his_check_state)

    def test_switch_off_bill_without_order_free(self):
        self.company.his_finance_confirms = False
        bill = self._bill_without_order()
        self.assertFalse(bill.his_check_state)

    def test_down_payment_on_hold(self):
        order = self._confirmed()
        pol = (
            self.env["purchase.order.line"]
            .sudo()
            .create(
                {
                    "order_id": order.id,
                    "name": "Down payment",
                    "is_downpayment": True,
                    "product_qty": 0,
                    "price_unit": 3000,
                }
            )
        )
        bill = (
            self.env["account.move"]
            .with_user(self.finance2)
            .create(
                {
                    "move_type": "in_invoice",
                    "partner_id": order.partner_id.id,
                    "invoice_date": fields.Date.today(),
                    "invoice_line_ids": [
                        (0, 0, {"name": "Down payment", "quantity": 1, "price_unit": 3000, "purchase_line_id": pol.id})
                    ],
                }
            )
        )
        bill.action_post()
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("Down payment", bill.his_check_reason)
        self.assertNotIn("received", bill.his_check_reason)

    def test_credit_note_with_order_terms_not_held(self):
        # Revue finale : l'assistant d'avoir vide les conditions de paiement.
        order = self._offer()
        order.payment_term_id = self.env.ref("account.account_payment_term_30days")
        order = self._confirmed(order)
        self._receive(order)
        bill = self._bill(order, post=False)
        bill.invoice_payment_term_id = order.payment_term_id
        bill.action_post()
        self.assertEqual(bill.his_check_state, "validated")
        reversal = (
            self.env["account.move.reversal"]
            .with_user(self.finance)
            .with_context(active_model="account.move", active_ids=bill.ids)
            .create({"journal_id": bill.journal_id.id, "date": fields.Date.today()})
        )
        reversal.refund_moves()
        refund = self.env["account.move"].search([("reversed_entry_id", "=", bill.id)])
        refund.action_post()
        self.assertFalse(refund.invoice_payment_term_id)
        self.assertEqual(refund.his_check_state, "validated", refund.his_check_reason)

    def test_bill_other_supplier(self):
        order = self._received_order()
        bill = self._bill(order, post=False)
        bill.partner_id = self.supplier_b
        bill.action_post()
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("Supplier B", bill.his_check_reason)

    def test_bill_other_payment_terms(self):
        order = self._offer()
        order.payment_term_id = self.env.ref("account.account_payment_term_30days")
        order = self._confirmed(order)
        self._receive(order)
        bill = self._bill(order, post=False)
        bill.invoice_payment_term_id = self.env.ref("account.account_payment_term_immediate")
        bill.action_post()
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("payment terms", bill.his_check_reason)
        same = self._bill(order, post=False, qty=0)
        same.invoice_payment_term_id = order.payment_term_id
        self.assertNotIn("payment terms", "\n".join(same._his_mismatches()))

    def test_held_bill_payment_refused(self):
        bill = self._bill(self._received_order(), price=9100)
        with self.assertRaises(UserError):
            self._register(bill)._create_payments()
        with self.assertRaises(UserError):
            bill.action_register_payment()

    def test_release_needs_reason_and_unblocks(self):
        bill = self._bill(self._received_order(), price=9100)
        with self.assertRaises(UserError):
            bill.with_user(self.officer)._his_decide("release", "x")
        action = bill.with_user(self.finance2).action_open_release()
        self.env["his.bill.decision"].with_user(self.finance2).with_context(action["context"]).create(
            {"reason": "Price increase agreed by phone."}
        ).action_apply()
        self.assertEqual(bill.his_check_state, "validated")
        self.assertNotEqual(bill.payment_state, "blocked")
        self.assertIn("Price increase agreed by phone.", bill.his_check_reason)
        self._register(bill)._create_payments()
        self.assertIn(bill.payment_state, ("paid", "in_payment"))

    def test_refuse_keeps_payment_blocked(self):
        bill = self._bill(self._received_order(), price=9100)
        bill.with_user(self.finance2)._his_decide("refuse", "Duplicate of BILL/0012.")
        self.assertEqual(bill.his_check_state, "refused")
        self.assertEqual(bill.payment_state, "blocked")

    def test_check_again_after_receipt(self):
        order = self._confirmed()
        bill = self._bill(order)
        self.assertEqual(bill.his_check_state, "reserve")
        self._receive(order)
        bill.with_user(self.finance2).action_his_check_again()
        self.assertEqual(bill.his_check_state, "validated")
        self.assertFalse(bill.his_first_check_clean, "le premier controle reste celui qui compte")

    def test_service_not_certified_held_then_rechecked(self):
        request = self._approved_request(
            "usual", lines=[{"product_id": self.repair.id, "product_qty": 1, "estimated_price_unit": 20000}]
        )
        order = self._source_rfq(request, self.supplier_a)
        order.order_line.price_unit = 20000
        self._confirmed(order)
        bill = self._bill(order)
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("not been confirmed done", bill.his_check_reason)
        self.env["his.service.done"].with_user(self.requester).with_context(his_order_ids=order.ids).create(
            {"period": "November 2026"}
        ).action_confirm()
        self.assertEqual(bill.his_check_state, "validated", bill.his_check_reason)

    def test_uom_cartons(self):
        dozen = self.env.ref("uom.product_uom_dozen")
        dozen.active = True
        order = self.env["purchase.order"].create(
            {
                "partner_id": self.supplier_a.id,
                "order_line": [
                    (
                        0,
                        0,
                        {"product_id": self.toner.id, "product_qty": 1, "product_uom_id": dozen.id, "price_unit": 1200},
                    )
                ],
            }
        )
        self._confirmed(order)
        self._receive(order)
        bill = self._bill(order, qty=12, price=100, uom=self.env.ref("uom.product_uom_unit"))
        self.assertEqual(bill.his_check_state, "validated", bill.his_check_reason)

    def test_partial_receipts_two_bills(self):
        order = self._confirmed()  # 2 toners
        self._receive(order, qty=1)
        first = self._bill(order, qty=1)
        self.assertEqual(first.his_check_state, "validated")
        second = self._bill(order, qty=1)
        self.assertEqual(second.his_check_state, "reserve", "1 recu, 2 factures")
        self._receive(order)
        second.with_user(self.finance2).action_his_check_again()
        self.assertEqual(second.his_check_state, "validated")

    def test_refund_not_held_for_quantity(self):
        order = self._received_order()
        self._bill(order)
        refund = self._bill(order, qty=1, move_type="in_refund")
        self.assertEqual(refund.his_check_state, "validated")

    def test_reset_to_draft_waits(self):
        bill = self._bill(self._received_order(), price=9100)
        bill.button_draft()
        self.assertEqual(bill.his_check_state, "waiting")
        bill.invoice_line_ids.price_unit = 9000
        bill.action_post()
        self.assertEqual(bill.his_check_state, "validated")

    def test_proof_required_in_wizard(self):
        bill = self._bill(self._received_order())
        with self.assertRaises(UserError):
            self._register(bill, proof=False)._create_payments()
        payments = self._register(bill)._create_payments()
        attachment = self.env["ir.attachment"].search(
            [("res_model", "=", "account.payment"), ("res_id", "in", payments.ids)]
        )
        self.assertEqual(attachment.name, "virement.pdf")

    def test_manual_supplier_payment_needs_attachment(self):
        journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.company.id)], limit=1
        )
        payment = self.env["account.payment"].create(
            {
                "payment_type": "outbound",
                "partner_type": "supplier",
                "partner_id": self.supplier_a.id,
                "amount": 1000,
                "journal_id": journal.id,
            }
        )
        with self.assertRaises(UserError):
            payment.action_post()
        self.env["ir.attachment"].create(
            {"name": "receipt.pdf", "datas": PROOF, "res_model": "account.payment", "res_id": payment.id}
        )
        payment.action_post()
        self.assertNotEqual(payment.state, "draft")

    # ------------------------------------------------------------------
    # Qui touche a une facture fournisseur
    # ------------------------------------------------------------------

    def _clerk(self):
        return new_test_user(self.env, login="his_clerk", groups="base.group_user,account.group_account_invoice")

    def test_only_finance_posts_resets_and_cancels(self):
        bill = self._bill(self._received_order())
        for user in (self.manager, self.director, self._clerk()):
            for action in ("button_draft", "button_cancel"):
                refused = self.assertRaisesRegex(UserError, "Only Finance")
                with self.subTest(user.login, action=action), refused, self.cr.savepoint():
                    getattr(bill.with_user(user), action)()
            for state in ("draft", "cancel"):
                refused = self.assertRaisesRegex(UserError, "Only Finance")
                with self.subTest(user.login, state=state), refused, self.cr.savepoint():
                    bill.with_user(user).write({"state": state})
        self.assertEqual((bill.state, bill.his_check_state), ("posted", "validated"))
        bill.with_user(self.finance2).button_draft()
        clerk = self.env["res.users"].search([("login", "=", "his_clerk")])
        with self.assertRaisesRegex(UserError, "Only Finance"), self.cr.savepoint():
            bill.with_user(clerk).action_post()
        bill.with_user(self.finance2).button_cancel()
        self.assertEqual(bill.state, "cancel")

    def test_only_finance_records_a_vendor_bill(self):
        clerk = self._clerk()
        vals = {"partner_id": self.supplier_a.id, "invoice_line_ids": [(0, 0, {"name": "Rent", "price_unit": 1000})]}
        Move = self.env["account.move"]
        for move_type in ("in_invoice", "in_refund", "in_receipt"):
            with self.subTest(move_type), self.assertRaisesRegex(UserError, "Only Finance"), self.cr.savepoint():
                Move.with_user(clerk).create({**vals, "move_type": move_type})
        customer = Move.with_user(clerk).create({**vals, "move_type": "out_invoice"})
        with self.assertRaisesRegex(UserError, "Only Finance"), self.cr.savepoint():
            customer.write({"move_type": "in_invoice"})
        customer.action_post()
        customer.button_draft()
        self.company.his_finance_confirms = False
        Move.with_user(clerk).create({**vals, "move_type": "in_invoice"})

    def test_a_bill_is_posted_through_its_check(self):
        bill = self._bill(self._received_order(), price=9500, post=False)
        with self.assertRaisesRegex(UserError, "with Confirm"), self.cr.savepoint():
            bill.write({"state": "posted"})
        vals = {
            "move_type": "in_invoice",
            "partner_id": self.supplier_a.id,
            "invoice_date": fields.Date.today(),
            "invoice_line_ids": [(0, 0, {"name": "Rent", "price_unit": 1000})],
        }
        Move = self.env["account.move"].with_user(self.finance2)
        for key, value in (
            ("default_his_check_state", "validated"),
            ("default_his_first_check_clean", True),
            ("default_state", "posted"),
        ):
            with self.subTest(key), self.assertRaises(UserError), self.cr.savepoint():
                Move.with_context(**{key: value}).create(vals)
        bill.action_post()
        self.assertEqual(bill.his_check_state, "reserve")

    def test_a_bill_posted_by_the_cron_waits_for_finance(self):
        bill = self._bill(self._received_order(), post=False)
        bill.auto_post = "at_date"
        self.env["account.move"].sudo().browse(bill.id)._post()
        self.assertEqual((bill.state, bill.his_check_state, bill.payment_state), ("posted", "reserve", "blocked"))
        bill.invoice_line_ids.purchase_line_id.order_id.with_user(self.storekeeper).sudo()._his_recheck_bills()
        self.assertEqual(bill.his_check_state, "reserve", "only a person of Finance clears it")
        bill.with_user(self.finance2).action_his_check_again()
        self.assertEqual(bill.his_check_state, "validated")

    def test_purchase_receipt_follows_the_check(self):
        receipt = self._bill_without_order("in_receipt")
        self.assertEqual((receipt.his_check_state, receipt.payment_state), ("reserve", "blocked"))
        with self.assertRaises(UserError):
            self._register(receipt).action_create_payments()
        receipt.with_user(self.finance2)._his_decide("release", "Taxi")
        steps = self.env["his.purchase.step"]
        with self.assertRaisesRegex(UserError, "Finance Head"), self.cr.savepoint():
            self._register(receipt, user=self.finance).action_create_payments()
        self._register(receipt).action_create_payments()
        self.assertIn("payment_posted", steps._his_file_steps(receipt).mapped("step"))
        linked = self._bill(self._received_order(), move_type="in_receipt")
        self.assertEqual(linked.his_check_state, "reserve", "the order does not count a receipt as invoiced")

    def test_bill_checker_cannot_align_the_order(self):
        order = self._received_order()
        bill = self._bill(order, price=9500)  # posted by finance2: on hold
        line = order.order_line
        line.with_user(self.finance2).price_unit = 9500
        step = self.env["his.purchase.step"]._his_file_steps(order)[:1]
        self.assertEqual((step.step, step.user_id), ("order_validated", self.finance2))
        self.assertIn("9000", step.reason)
        self.assertIn("9500", step.reason)
        with self.assertRaisesRegex(UserError, "another person must do"):
            bill.with_user(self.finance2).action_his_check_again()
        bill.with_user(self.finance_head).action_his_check_again()
        self.assertEqual(bill.his_check_state, "validated")

    def test_every_change_of_a_confirmed_order_is_a_step(self):
        order = self._received_order()
        self._bill(order)  # clean: checked by finance2
        line = order.order_line
        term = self.env["account.payment.term"].create({"name": "90 days"})
        for change in (
            lambda o: o.order_line.write({"product_qty": 3}),
            lambda o: o.write({"order_line": [(0, 0, {"product_id": line.product_id.id, "product_qty": 1})]}),
            lambda o: o.write({"payment_term_id": term.id}),
        ):
            with self.assertRaisesRegex(UserError, "another person must do"), self.cr.savepoint():
                change(order.with_user(self.finance2))
        count = len(order.his_step_ids)
        order.with_user(self.finance).write({"order_line": [(1, line.id, {"product_qty": line.product_qty})]})
        order.invalidate_recordset(["his_step_ids"])
        self.assertEqual(len(order.his_step_ids), count, "no change, no step")
        order.with_user(self.finance).payment_term_id = term
        order.invalidate_recordset(["his_step_ids"])
        self.assertEqual(len(order.his_step_ids), count + 1)
