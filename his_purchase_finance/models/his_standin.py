# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""La Finance n'assure jamais l'interim des Achats (grille du 2026-12-09)."""

from odoo import _, api, models
from odoo.exceptions import ValidationError

PURCHASING = ("purchase.group_purchase_user", "purchase.group_purchase_manager")


class HisStandin(models.Model):
    _inherit = "his.standin"

    @api.constrains("standin_id", "role_ids")
    def _check_finance_not_for_purchasing(self):
        purchasing = self.env["res.groups"]
        for xmlid in PURCHASING:
            purchasing |= self.env.ref(xmlid)
        for record in self:
            if record.role_ids.group_ids & purchasing and record.standin_id.sudo().has_group(
                "his_purchase_finance.group_finance"
            ):
                raise ValidationError(
                    _("%s is in Finance: Finance never stands in for Purchasing.", record.standin_id.name)
                )
