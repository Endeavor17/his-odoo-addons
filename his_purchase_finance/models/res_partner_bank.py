# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Compte bancaire fournisseur : qui le saisit ne l'approuve pas (2026-12-09)."""

from odoo import api, fields, models


class ResPartnerBank(models.Model):
    _inherit = "res.partner.bank"

    @api.model_create_multi
    def create(self, vals_list):
        Step = self.env["his.purchase.step"]
        if Step._his_active() and any(vals.get("allow_out_payment") for vals in vals_list):
            # saisir et approuver d'un meme geste : deux etapes pour une personne
            Step._his_raise("bank_entered", fields.Datetime.now(), "bank_trusted")
        banks = super().create(vals_list)
        for bank in banks:
            Step._his_log("bank_entered", (bank, bank.partner_id))
        return banks

    def write(self, vals):
        Step = self.env["his.purchase.step"]
        trusted = self.browse()
        if vals.get("allow_out_payment") and Step._his_active():
            trusted = self.filtered(lambda b: not b.allow_out_payment)
            for bank in trusted:
                if bank.create_uid == self.env.user:
                    Step._his_raise("bank_entered", bank.create_date, "bank_trusted")
        res = super().write(vals)
        for bank in trusted:
            Step._his_log("bank_trusted", (bank, bank.partner_id))
        return res
