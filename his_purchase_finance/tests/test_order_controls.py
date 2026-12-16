# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from .test_bill_check import TestBillCheck


@tagged("post_install", "-at_install")
class TestOrderControls(TestBillCheck):
    """Devis joint, tableau comparatif, commande confirmee verrouillee, avoir du,
    cloture du dossier (procedure 3.1, 3.2, 5, 8.4.3, 9.3)."""

    # ------------------------------------------------------------------
    # Devis joint et tableau comparatif
    # ------------------------------------------------------------------

    def test_send_needs_quote_file(self):
        order = self._offer()
        with self.assertRaisesRegex(UserError, "quote"):
            self._send(order, quote=False)
        self._attach(order, "offre.pdf")
        self._send(order, quote=False)
        self.assertTrue(order.his_sent_to_finance_on)

    def test_rfq_report_not_a_quote(self):
        order = self._offer()
        self._attach(order, "Request for Quotation - %s.pdf" % order.name)
        with self.assertRaises(UserError):
            self._send(order, quote=False)

    def test_comparison_posted(self):
        order = self._offer(price=75000)
        self._alternative(order, self.supplier_b, 76000)
        self._alternative(order, self.supplier_c, 77000)
        self._send(order, criterion="lowest_price", note="")
        bodies = "".join(order.message_ids.mapped("body"))
        self.assertIn("<table", bodies)
        for name in ("Supplier A", "Supplier B", "Supplier C"):
            self.assertIn(name, bodies)

    # ------------------------------------------------------------------
    # Commande confirmee : seule la Finance la change
    # ------------------------------------------------------------------

    def test_buyer_cannot_change_confirmed(self):
        order = self._confirmed()
        self.env.invalidate_all()
        with self.assertRaises(UserError):
            order.order_line.with_user(self.officer).product_qty = 5
        with self.assertRaises(UserError):
            order.with_user(self.officer).button_cancel()
        with self.assertRaises(UserError):
            order.with_user(self.officer).payment_term_id = self.env.ref("account.account_payment_term_30days")
        order.order_line.with_user(self.finance).product_qty = 3
        self.assertEqual(order.order_line.product_qty, 3)

    def test_receipt_and_service_after_lock(self):
        order = self._confirmed()
        storekeeper = new_test_user(self.env, login="his_storekeeper_lock", groups="stock.group_stock_user")
        picking = order.picking_ids.with_user(storekeeper)
        picking.move_ids.quantity = 2
        picking.button_validate()
        self.assertEqual(order.order_line.qty_received, 2)

    def test_down_payment_by_buyer(self):
        order = self._confirmed()
        bill = (
            self.env["account.move"]
            .with_user(self.finance2)
            .create(
                {
                    "move_type": "in_invoice",
                    "partner_id": order.partner_id.id,
                    "invoice_date": fields.Date.today(),
                    "invoice_line_ids": [(0, 0, {"name": "Advance 30%", "quantity": 1, "price_unit": 5400})],
                }
            )
        )
        line = bill.invoice_line_ids
        self.env.invalidate_all()
        wizard = (
            self.env["bill.to.po.wizard"]
            .with_user(self.officer)
            .with_context(active_ids=[-line.id])
            .create({"purchase_order_id": order.id})
        )
        wizard.action_add_downpayment()
        self.assertTrue(order.order_line.filtered("is_downpayment"))
        bill.action_post()
        self.assertEqual(bill.his_check_state, "reserve")
        self.assertIn("Down payment", bill.his_check_reason)

    def test_final_bill_after_down_payment_not_held(self):
        # Revue finale : la ligne de deduction de l'acompte (quantite -1) ne
        # remet pas la facture finale en reserve.
        order = self._order_with_down_payment()
        self._receive(order)
        action = order.with_user(self.finance2).action_create_invoice()
        final = self.env["account.move"].browse(action["res_id"])
        final.invoice_date = fields.Date.today()
        final.action_post()
        self.assertTrue(final.invoice_line_ids.filtered(lambda line: line.is_downpayment and line.quantity < 0))
        self.assertEqual(final.his_check_state, "validated", final.his_check_reason)

    def _order_with_down_payment(self):
        """Commande confirmee avec un acompte autorise par la Finance."""
        order = self._confirmed()
        bill = (
            self.env["account.move"]
            .with_user(self.finance2)
            .create(
                {
                    "move_type": "in_invoice",
                    "partner_id": order.partner_id.id,
                    "invoice_date": fields.Date.today(),
                    "invoice_line_ids": [(0, 0, {"name": "Advance 30%", "quantity": 1, "price_unit": 5400})],
                }
            )
        )
        self.env["bill.to.po.wizard"].with_user(self.officer).with_context(
            active_ids=[-bill.invoice_line_ids.id]
        ).create({"purchase_order_id": order.id}).action_add_downpayment()
        bill.action_post()
        bill.with_user(self.finance2)._his_decide("release", "Advance agreed in the order terms")
        return order

    # ------------------------------------------------------------------
    # Avoir du apres retour
    # ------------------------------------------------------------------

    def _return(self, order, qty):
        picking = order.picking_ids.filtered(lambda p: p.state == "done")
        wizard = (
            self.env["stock.return.picking"]
            .with_context(active_id=picking.id, active_ids=picking.ids, active_model="stock.picking")
            .create({})
        )
        wizard.product_return_moves.quantity = qty
        res = wizard.action_create_returns()
        back = self.env["stock.picking"].browse(res["res_id"])
        back.move_ids.quantity = qty
        back.button_validate()

    def test_credit_note_due(self):
        order = self._received_order()
        self._bill(order)
        self._return(order, 1)
        line = order.order_line
        self.assertEqual(line.qty_received, 1)
        self.assertEqual(line.his_qty_to_refund, 1)
        self.assertEqual(order.his_amount_to_refund, line.price_unit)
        due = self.env["purchase.order"].search([("his_amount_to_refund", ">", 0)])
        self.assertIn(order, due)

    # ------------------------------------------------------------------
    # Cloture du dossier
    # ------------------------------------------------------------------

    def _rate_both(self, order):
        Rating = self.env["his.supplier.rating"]
        Rating.with_user(self.officer).create(
            {
                "order_id": order.id,
                **{
                    f: 4
                    for f in (
                        "purchase_delay",
                        "purchase_quality",
                        "purchase_compliance",
                        "purchase_quantity",
                        "purchase_responsiveness",
                        "purchase_warranty",
                        "purchase_price",
                    )
                },
            }
        )
        Rating.with_user(self.finance).create(
            {
                "order_id": order.id,
                **{
                    f: 4
                    for f in (
                        "finance_admin",
                        "finance_invoicing",
                        "finance_bank",
                        "finance_payment_terms",
                        "finance_anomalies",
                    )
                },
            }
        )

    def test_close_file(self):
        order = self._received_order()
        bill = self._bill(order)
        with self.assertRaisesRegex(UserError, "paid"):
            order.with_user(self.finance).action_his_close_file()
        self._register(bill)._create_payments()
        self.assertIn(bill.payment_state, ("paid", "in_payment"))
        with self.assertRaisesRegex(UserError, "rat"):
            order.with_user(self.finance).action_his_close_file()
        self._rate_both(order)
        self.assertTrue(order.his_ready_to_close)
        self.assertIn(order, self.env["purchase.order"].search([("his_ready_to_close", "=", True)]))
        self.env.invalidate_all()
        with self.assertRaises(UserError):
            order.with_user(self.officer).action_his_close_file()
        order.with_user(self.finance).action_his_close_file()
        self.assertTrue(order.his_closed_on)
        self.assertTrue(order.locked)

    def test_close_blocked_by_open_anomaly(self):
        order = self._received_order()
        self._register(self._bill(order))._create_payments()
        self._rate_both(order)
        self.env["his.purchase.anomaly"].with_user(self.officer)._his_declare(order, "damage", "Dented")
        with self.assertRaisesRegex(UserError, "ANO/"):
            order.with_user(self.finance).action_his_close_file()

    def test_buyer_cannot_cancel_order_with_finance(self):
        order = self._offer()
        self._send(order)
        with self.assertRaises(UserError):
            order.with_user(self.officer).button_cancel()
        self.assertNotEqual(order.state, "cancel")
        # retournee a l'acheteur, elle redevient a lui
        order.with_user(self.finance)._his_return("Prix a revoir")
        order.with_user(self.officer).button_cancel()
        self.assertEqual(order.state, "cancel")

    def test_sender_does_not_confirm_own_order(self):
        order = self._offer()
        self._send(order)
        # l'acheteur passe ensuite a la Finance : toujours pas sur la commande qu'il a envoyee
        self.officer.group_ids |= self.env.ref("his_purchase_finance.group_finance")
        with self.assertRaisesRegex(UserError, "another person must do"):
            order.with_user(self.officer).button_confirm()
        other = new_test_user(self.env, login="his_finance_2", groups="his_purchase_finance.group_finance")
        order.with_user(other).button_confirm()
        self.assertIn(order.state, ("purchase", "to approve"))

    def test_downpayment_flag_does_not_unlock(self):
        order = self._confirmed()
        Line = self.env["purchase.order.line"].with_user(self.officer)
        with self.assertRaisesRegex(UserError, "only Finance"):
            Line.create(
                {
                    "order_id": order.id,
                    "product_id": self.toner.id,
                    "product_qty": 5,
                    "price_unit": 9000,
                    "is_downpayment": True,
                }
            )
        with self.assertRaisesRegex(UserError, "only Finance"):
            order.order_line.with_user(self.officer).write({"is_downpayment": True, "product_qty": 5})

    def test_downpayment_line_does_not_become_a_purchase(self):
        order = self._order_with_down_payment()
        advance = order.order_line.filtered(lambda line: line.is_downpayment and not line.display_type)
        with self.assertRaisesRegex(UserError, "only Finance"):
            advance.with_user(self.officer).write(
                {"product_id": self.toner.id, "product_uom_id": self.toner.uom_id.id, "product_qty": 5}
            )

    def test_buyer_cannot_change_confirmed_by_unit_or_by_moving_a_line(self):
        order = self._confirmed()
        line = self._offer().order_line
        with self.assertRaisesRegex(UserError, "only Finance"):
            order.order_line.with_user(self.officer).product_uom_id = self.env.ref("uom.product_uom_dozen")
        with self.assertRaisesRegex(UserError, "only Finance"):
            line.with_user(self.officer).order_id = order
        sent = self._offer()
        self._send(sent)
        with self.assertRaisesRegex(UserError, "with Finance"):
            line.with_user(self.officer).order_id = sent
