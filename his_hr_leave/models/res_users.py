from odoo import api, fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    his_annual_accruing = fields.Float(
        string="Annual Leave Accruing",
        compute="_compute_his_annual_accruing",
        help="Earned in the current reference year, usable from the next 1 July.",
    )

    @property
    def SELF_READABLE_FIELDS(self):
        return [*super().SELF_READABLE_FIELDS, "his_annual_accruing"]

    @api.depends_context("uid")
    def _compute_his_annual_accruing(self):
        # Le sien seulement (ou la RH) : res.users est lisible de tous les internes.
        hr = self.env.user.has_group("hr.group_hr_user")
        for user in self:
            own = user == self.env.user or hr
            user.his_annual_accruing = (own and user.sudo().employee_id.his_annual_accruing) or 0.0
