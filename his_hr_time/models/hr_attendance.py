from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    his_from_punches = fields.Boolean(
        string="From Turnstiles", readonly=True, help="Rebuilt from the turnstile punches of the work day."
    )
    his_work_date = fields.Date(string="Work Day", readonly=True, index=True)

    def _his_check_not_own(self):
        """Pointer passe par la borne ou le bouton Presence (en sudo) ; corriger le sien revient a un autre."""
        if not self.env.su and self.env.user in self.sudo().employee_id.user_id:
            raise AccessError(_("You cannot change your own attendance: another officer does it."))

    def _update_overtime(self, attendance_domain=None):
        # Le coeur efface et recree les lignes : un recalcul, pas une decision de qui corrige une presence.
        return super(HrAttendance, self.sudo())._update_overtime(attendance_domain)

    @api.model_create_multi
    def create(self, vals_list):
        attendances = super().create(vals_list)
        attendances._his_check_not_own()
        return attendances

    def unlink(self):
        self._his_check_not_own()
        return super().unlink()

    def write(self, vals):
        self._his_check_not_own()
        # Corrigee a la main : la presence n'est plus refaite par les pointages.
        if {"check_in", "check_out"} & vals.keys() and not self.env.context.get("his_rebuild"):
            vals = {**vals, "his_from_punches": False}
        res = super().write(vals)
        self._his_check_not_own()  # une presence passee a son nom
        return res
