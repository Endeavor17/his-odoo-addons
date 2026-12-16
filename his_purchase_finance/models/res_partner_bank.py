# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Compte bancaire fournisseur : qui le saisit ou le modifie ne l'approuve pas (2026-12-09).

Hors regle : les comptes des salaries et ceux de nos societes.
"""

from odoo import api, fields, models

ENTRY_FIELDS = {"acc_number", "partner_id"}


class ResPartnerBank(models.Model):
    _inherit = "res.partner.bank"

    def _his_is_ruled(self, holder=None):
        """Compte d'un tiers (fournisseur) : ni un salarie, ni une de nos societes. `holder` : son futur titulaire."""
        self.ensure_one()
        holder = holder or self.partner_id
        partner = holder.commercial_partner_id.sudo()
        if partner.employee_ids or holder.sudo().employee_ids:
            return False
        return not self.env["res.company"].sudo().search_count([("partner_id", "=", partner.id)])

    def _his_entered_by(self):
        """Qui a saisi le numero en dernier : la derniere ligne « saisi », sinon le createur."""
        self.ensure_one()
        line = (
            self.env["his.purchase.step"]
            .sudo()
            .search([("bank_id", "=", self.id), ("step", "=", "bank_entered")], limit=1)
        )
        return line.user_id or self.create_uid

    @api.model_create_multi
    def create(self, vals_list):
        Step = self.env["his.purchase.step"]
        banks = super().create(vals_list)
        for bank in banks.filtered(lambda b: b._his_is_ruled()):
            if bank.allow_out_payment and Step._his_active(bank):
                # saisir et approuver d'un meme geste : deux etapes pour une personne
                Step._his_raise("bank_entered", fields.Datetime.now(), "bank_trusted")
            Step._his_log("bank_entered", (bank, bank.partner_id))
        return banks

    def write(self, vals):
        Step = self.env["his.purchase.step"]
        trusted = self.browse()
        if vals.get("allow_out_payment") and Step._his_active(self):
            holder = self.env["res.partner"].browse(vals.get("partner_id"))
            trusted = self.filtered(
                lambda b: not b.allow_out_payment and (b._his_is_ruled() or b._his_is_ruled(holder))
            )
            for bank in trusted:
                # Changer le numero et l'approuver d'un meme geste : deux etapes pour une personne.
                changed = (
                    vals.get("acc_number", bank.acc_number) != bank.acc_number
                    or vals.get("partner_id", bank.partner_id.id) != bank.partner_id.id
                )
                if changed or bank._his_entered_by() == self.env.user:
                    Step._his_raise("bank_entered", bank.create_date, "bank_trusted")
        res = super().write(vals)
        if ENTRY_FIELDS & set(vals):
            for bank in self.filtered(lambda b: b._his_is_ruled()):
                Step._his_log("bank_entered", (bank, bank.partner_id))
        for bank in trusted:
            Step._his_log("bank_trusted", (bank, bank.partner_id))
        return res
