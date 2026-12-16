# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Cosignature du paiement par le Directeur executif (grille du 2026-12-09).

Exigee des le seuil de la societe (TTC, mesure sur la facture : payer en
plusieurs fois n'y echappe pas) ; facultative en dessous, elle leve alors les
paires « commande validee / demande ou devis approuve » x « paiement ».
"""

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

DIRECTOR = "his_purchase.group_purchase_director"
COSIGN_FIELDS = {"his_cosigned_by_id", "his_cosigned_on"}
# Changer ces champs d'un paiement brouillon annule sa cosignature.
PAYMENT_TERMS = {
    "amount",
    "currency_id",
    "partner_id",
    "partner_type",
    "destination_account_id",
    "journal_id",
    "partner_bank_id",
    "payment_type",
}


def _check_cosign_fields(env, vals_list):
    """readonly ne protege pas d'un appel RPC : seule l'action de cosignature (sudo) ecrit ces champs."""
    if not env.su and any(COSIGN_FIELDS & set(vals) for vals in vals_list):
        raise AccessError(_("Only the co-sign action records a co-signature."))


def _check_created_cosign(records):
    """Sur le resultat : un default_his_cosigned_by_id du contexte ne passe pas par les valeurs."""
    if not records.env.su and any(r.his_cosigned_by_id or r.his_cosigned_on for r in records):
        raise AccessError(_("Only the co-sign action records a co-signature."))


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
            Step._his_check("payment_cosigned", record)
            record.sudo().write({"his_cosigned_by_id": self.env.user.id, "his_cosigned_on": fields.Datetime.now()})
            record.sudo().message_post(body=_("Payment co-signed by %s.", self.env.user.name))
            Step._his_log("payment_cosigned", record, decision="approved")
        return True


class AccountMove(models.Model):
    _name = "account.move"
    _inherit = ["account.move", "his.payment.cosign.mixin"]

    @api.model_create_multi
    def create(self, vals_list):
        _check_cosign_fields(self.env, vals_list)
        records = super().create(vals_list)
        _check_created_cosign(records)
        return records

    def write(self, vals):
        _check_cosign_fields(self.env, [vals])
        return super().write(vals)

    def button_draft(self):
        res = super().button_draft()
        # Une facture remise en brouillon peut changer : sa cosignature ne vaut plus.
        self.filtered("his_cosigned_by_id").sudo().write({"his_cosigned_by_id": False, "his_cosigned_on": False})
        return res


class AccountPayment(models.Model):
    _name = "account.payment"
    _inherit = ["account.payment", "his.payment.cosign.mixin"]

    @api.model_create_multi
    def create(self, vals_list):
        _check_cosign_fields(self.env, vals_list)
        records = super().create(vals_list)
        _check_created_cosign(records)
        return records

    def write(self, vals):
        _check_cosign_fields(self.env, [vals])
        changed = self.filtered("his_cosigned_by_id")._his_unposted() if PAYMENT_TERMS & set(vals) else self.browse()
        res = super().write(vals)
        # Le Directeur a cosigne un montant, un fournisseur, un compte : en changer annule la cosignature.
        if changed:
            changed.sudo().write({"his_cosigned_by_id": False, "his_cosigned_on": False})
        return res
