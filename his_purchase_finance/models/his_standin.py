# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""La Finance n'assure jamais l'interim des Achats (grille du 2026-12-09)."""

from odoo import _, api, models
from odoo.exceptions import ValidationError


class HisStandin(models.Model):
    _inherit = "his.standin"

    @api.constrains("holder_id", "standin_id", "role_ids")
    def _check_finance_not_for_purchasing(self):
        buyer = self.env.ref("purchase.group_purchase_user")
        manager = self.env.ref("purchase.group_purchase_manager")
        for record in self:
            granted = record.role_ids.group_ids
            # Le Responsable Finance implique Utilisateur Achats : seul un role d'achat donne, ou qui
            # implique le responsable achats (Directeur executif), est un role des Achats.
            purchasing = granted & (buyer | manager) or manager in granted.all_implied_ids
            if purchasing and record.standin_id.sudo().has_group("his_purchase_finance.group_finance"):
                raise ValidationError(
                    _("%s is in Finance: Finance never stands in for Purchasing.", record.standin_id.name)
                )

    def _his_check_separation(self):
        # La personne a pu entrer en Finance depuis la creation du brouillon.
        self._check_finance_not_for_purchasing()
        return super()._his_check_separation()
