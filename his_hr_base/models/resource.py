# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models


class ResourceResource(models.Model):
    """La ressource porte le compte, l'horaire et le fuseau de la fiche salarie : memes regles."""

    _inherit = "resource.resource"

    def _his_employees(self):
        return self.sudo().with_context(active_test=False).employee_id.sudo(self.env.su)

    def write(self, vals):
        employees = self._his_employees()
        employees._his_check_not_own_record(vals)
        employees._his_check_user_link(vals)
        return super().write(vals)

    def unlink(self):
        self._his_employees()._his_check_not_own_record()
        return super().unlink()


class ResourceCalendarLeaves(models.Model):
    """Une absence posee sur sa propre ressource vaudrait un conge que personne n'a decide."""

    _inherit = "resource.calendar.leaves"

    @api.model_create_multi
    def create(self, vals_list):
        leaves = super().create(vals_list)
        leaves.resource_id._his_employees()._his_check_not_own_record()
        return leaves

    def write(self, vals):
        self.resource_id._his_employees()._his_check_not_own_record()
        res = super().write(vals)
        self.resource_id._his_employees()._his_check_not_own_record()
        return res

    def unlink(self):
        self.resource_id._his_employees()._his_check_not_own_record()
        return super().unlink()
