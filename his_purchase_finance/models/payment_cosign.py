# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Cosignature du paiement par le Directeur executif (grille du 2026-12-09).

Exigee des le seuil de la societe (TTC, mesure sur la facture : payer en
plusieurs fois n'y echappe pas) ; facultative en dessous, elle leve alors les
paires « commande validee / demande ou devis approuve » x « paiement ».
"""

from odoo import _, fields, models
from odoo.exceptions import UserError

DIRECTOR = "his_purchase.group_purchase_director"


class HisPaymentCosign(models.AbstractModel):
    _name = "his.payment.cosign.mixin"
    _description = "Payment Co-Signature"

    his_cosigned_by_id = fields.Many2one("res.users", string="Co-Signed By", readonly=True, copy=False)
    his_cosigned_on = fields.Datetime(string="Co-Signed On", readonly=True, copy=False)

    def _his_needs_cosign(self, amount):
        """Le montant TTC (devise de la societe) atteint le seuil de cosignature."""
        self.ensure_one()
        threshold = self.company_id.his_payment_cosign_threshold
        return bool(threshold) and self.company_id.currency_id.compare_amounts(abs(amount), threshold) >= 0

    def action_his_cosign(self):
        if not self.env.user.has_group(DIRECTOR):
            raise UserError(_("Only the executive director co-signs a supplier payment."))
        Step = self.env["his.purchase.step"]
        for record in self:
            record.sudo().write({"his_cosigned_by_id": self.env.user.id, "his_cosigned_on": fields.Datetime.now()})
            record.sudo().message_post(body=_("Payment co-signed by %s.", self.env.user.name))
            Step._his_log("payment_cosigned", record, decision="approved")
        return True


class AccountMove(models.Model):
    _name = "account.move"
    _inherit = ["account.move", "his.payment.cosign.mixin"]


class AccountPayment(models.Model):
    _name = "account.payment"
    _inherit = ["account.payment", "his.payment.cosign.mixin"]
