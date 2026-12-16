# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models


class HrVersion(models.Model):
    """Le contrat et l'horaire : meme regle que la fiche, on ne tient pas les siens."""

    _inherit = "hr.version"

    @api.model_create_multi
    def create(self, vals_list):
        versions = super().create(vals_list)
        versions.employee_id._his_check_not_own_record()
        return versions

    def write(self, vals):
        self.employee_id._his_check_not_own_record(vals)
        res = super().write(vals)
        if "employee_id" in vals:
            self.employee_id._his_check_not_own_record()
        return res

    def unlink(self):
        self.employee_id._his_check_not_own_record()
        return super().unlink()
