# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class ResUsers(models.Model):
    _inherit = "res.users"

    def action_create_employee(self):
        """L'administrateur des acces cree aussi sa propre fiche : ailleurs, nul ne tient la sienne."""
        compte = self
        if self == self.env.user and self.env.user.has_group("base.group_erp_manager"):
            self.env["hr.employee"].check_access("create")
            compte = self.sudo()
        return super(ResUsers, compte).action_create_employee()
