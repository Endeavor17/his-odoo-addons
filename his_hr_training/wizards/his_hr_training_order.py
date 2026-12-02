from odoo import _, fields, models
from odoo.addons.his_purchase.models.purchase_order import CRITERIA
from odoo.exceptions import UserError

from ..models.common import param


class HisHrTrainingOrder(models.TransientModel):
    """Demande de bon de commande depuis la session (W2-07 Δ5) : la demande de
    prix part a la Finance par l'assistant de la Finance lui-meme, pour que
    toutes ses regles s'appliquent (devis joint, motif, 3 devis)."""

    _name = "his.hr.training.order"
    _description = "Training Purchase Order Request"

    event_id = fields.Many2one("event.event", required=True)
    criterion = fields.Selection(CRITERIA, string="Choice Criterion", required=True, default="quality")
    note = fields.Text()

    def action_confirm(self):
        self.ensure_one()
        event = self.event_id
        event._his_check_training_user()
        if event.his_training_state != "ready":
            raise UserError(_("%s is not ready for a purchase order.", event.name))
        if event.his_currency_id.is_zero(event.his_cost) or event.his_provider_kind == "inhouse":
            raise UserError(_("%s has no cost: no purchase order is needed.", event.name))
        previous = event.sudo().his_order_id
        if previous and not event.his_order_resend:
            raise UserError(_("%(session)s already has %(order)s.", session=event.name, order=previous.name))
        proformas = event.his_document_ids.filtered(lambda d: d.kind == "proforma" and d.file)
        if not proformas:
            raise UserError(_("Attach the provider's proforma to %s first.", event.name))
        product = self.env.ref("his_hr_training.product_training_service")
        company = event._his_company()
        if previous and previous.state in ("draft", "sent"):
            # Renvoyee par la Finance : la meme demande de prix repart, montant a jour.
            order = previous
            order.order_line.filtered(lambda line: line.product_id == product).price_unit = event.his_cost
            return self._his_send(order)
        order = (
            self.env["purchase.order"]
            .sudo()
            .with_company(company)
            .create(
                {
                    "partner_id": event.his_provider_id.id,
                    "company_id": company.id,
                    "his_training_event_id": event.id,
                    "origin": event.name,
                    "order_line": [
                        (
                            0,
                            0,
                            {
                                "product_id": product.id,
                                "name": event.name,
                                "product_qty": 1,
                                "price_unit": event.his_cost,
                            },
                        )
                    ],
                }
            )
        )
        return self._his_send(order, proformas)

    def _his_send(self, order, proformas=None):
        event = self.event_id
        Attachment = self.env["ir.attachment"].sudo()
        for doc in proformas or []:
            Attachment.create(
                {
                    "name": doc.file_name or "proforma.pdf",
                    "datas": doc.file,
                    "res_model": "purchase.order",
                    "res_id": order.id,
                }
            )
        # Le meme chemin que l'acheteur : controles d'envoi (identifiants,
        # devis joint), puis l'assistant de choix (motif, regle des 3 devis).
        action = order.action_his_send_to_finance()
        if isinstance(action, dict):
            self.env["his.purchase.choice"].sudo().with_context(**action.get("context", {})).create(
                {"order_id": order.id, "criterion": self.criterion, "note": self.note}
            ).action_confirm()
        hours = param(self.env, "training_order_hours", 48)
        due = fields.Datetime.add(fields.Datetime.now(), hours=hours)
        event.sudo().write(
            {"his_order_id": order.id, "his_order_due": due, "his_order_reminded": False, "his_order_escalated": False}
        )
        return {"type": "ir.actions.act_window_close"}
