# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64

from odoo import fields
from odoo.addons.his_purchase.tests.common import HisPurchaseCase
from odoo.tests import new_test_user

PROOF = base64.b64encode(b"virement 0042")


class HisFinanceCase(HisPurchaseCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.finance = new_test_user(
            cls.env,
            login="his_finance",
            name="Meriem Finance",
            groups="his_purchase_finance.group_finance",
            email="finance@example.com",
        )
        # Separation des taches : la Finance qui confirme ne controle pas la facture.
        cls.finance2 = new_test_user(
            cls.env,
            login="his_finance2",
            name="Rania Accountant",
            groups="his_purchase_finance.group_finance",
            email="finance2@example.com",
        )
        cls.finance_head = new_test_user(
            cls.env,
            login="his_finance_head",
            name="Head of Finance",
            groups="his_purchase_finance.group_finance_head",
            email="finance.head@example.com",
        )
        cls.storekeeper = new_test_user(
            cls.env, login="his_storekeeper", name="Omar Storekeeper", groups="stock.group_stock_user"
        )
        cls.company.his_finance_confirms = True
        suppliers = cls.supplier_a | cls.supplier_b | cls.supplier_c | cls.supplier_ifu
        # Exemptes de pieces : les tests du dossier fournisseur les ajoutent eux-memes.
        suppliers.sudo().write({"his_documents_exempt": True, "his_supplier_status": "validated"})

    def _offer(self, supplier=None, price=9000, purchase_type="usual"):
        """Une demande approuvee et sa demande de prix chiffree (2 toners)."""
        request = self._approved_request(purchase_type)
        order = self._source_rfq(request, supplier or self.supplier_a)
        order.order_line.price_unit = price
        return order

    def _attach(self, record, name):
        return self.env["ir.attachment"].create(
            {"name": name, "datas": base64.b64encode(b"%PDF devis"), "res_model": record._name, "res_id": record.id}
        )

    def _send(self, order, criterion="quality", note="Original cartridges.", quote=True):
        if quote and not order._his_quote_files():
            # Le devis du fournisseur, exige a l'envoi (procedure 3.1).
            self._attach(order, "devis-fournisseur.pdf")
        action = order.with_user(self.officer).action_his_send_to_finance()
        wizard = (
            self.env["his.purchase.choice"]
            .with_user(self.officer)
            .with_context(action["context"])
            .create({"order_id": order.id, "criterion": criterion, "note": note})
        )
        return wizard.action_confirm()

    def _confirmed(self, order=None, **kwargs):
        """Commande envoyee, confirmee par la Finance et approuvee : en commande."""
        order = order or self._offer(**kwargs)
        self._send(order)
        # la grille du 2026-12-09 : grosse commande au Responsable Finance, devis du directeur
        confirmer = self.finance_head if order.with_user(self.finance)._his_needs_finance_head() else self.finance
        order.with_user(confirmer).button_confirm()
        if order.state == "to approve":
            approver = self.director if order._his_director_reason() else self.manager
            order.with_user(approver).button_approve()
        return order

    def _receive(self, order, qty=None):
        picking = order.picking_ids.filtered(lambda p: p.state not in ("done", "cancel"))
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty if qty is None else qty
        res = picking.button_validate()
        if isinstance(res, dict) and res.get("res_model") == "stock.backorder.confirmation":
            self.env[res["res_model"]].with_context(res["context"]).create({}).process()

    def _bill(self, order, qty=None, price=None, uom=None, move_type="in_invoice", extra_line=False, post=True):
        pol = order.order_line[0]
        lines = [
            (
                0,
                0,
                {
                    "product_id": pol.product_id.id,
                    "quantity": pol.product_qty if qty is None else qty,
                    "price_unit": pol.price_unit if price is None else price,
                    "product_uom_id": (uom or pol.product_uom_id).id,
                    "tax_ids": [(6, 0, pol.tax_ids.ids)],
                    "purchase_line_id": pol.id,
                },
            )
        ]
        if extra_line:
            lines.append((0, 0, {"name": "Transport", "quantity": 1, "price_unit": 500, "tax_ids": [(5, 0, 0)]}))
        bill = (
            self.env["account.move"]
            .with_user(self.finance2)
            .create(
                {
                    "move_type": move_type,
                    "partner_id": order.partner_id.id,
                    "invoice_date": fields.Date.today(),
                    "invoice_line_ids": lines,
                }
            )
        )
        if post:
            bill.action_post()
        return bill

    def _register(self, bill, proof=PROOF, user=None, **vals):
        vals.setdefault("his_bank_reference", "VIR 2026-0042")
        return (
            self.env["account.payment.register"]
            .with_user(user or self.finance_head)
            .with_context(active_model="account.move", active_ids=bill.ids)
            .create({"his_proof": proof, "his_proof_name": "virement.pdf", **vals})
        )

    def _received_order(self):
        order = self._confirmed()
        self._receive(order)
        return order

    def _bill_without_order(self, move_type="in_invoice", post=True):
        bill = (
            self.env["account.move"]
            .with_user(self.finance)
            .create(
                {
                    "move_type": move_type,
                    "partner_id": self.supplier_a.id,
                    "invoice_date": fields.Date.today(),
                    "invoice_line_ids": [(0, 0, {"name": "Rent", "quantity": 1, "price_unit": 1000})],
                }
            )
        )
        if post:
            bill.action_post()
        return bill

    def _bill_and_pay(self, order):
        """Recoit la commande, la facture et la paie : (facture, paiement)."""
        self._receive(order)
        bill = self._bill(order)
        self._register(bill).action_create_payments()
        return bill, bill.matched_payment_ids
