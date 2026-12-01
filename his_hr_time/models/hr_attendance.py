from odoo import fields, models


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    his_from_punches = fields.Boolean(
        string="From Turnstiles", readonly=True, help="Rebuilt from the turnstile punches of the work day."
    )
    his_work_date = fields.Date(string="Work Day", readonly=True, index=True)

    def write(self, vals):
        # Corrigee a la main : la presence n'est plus refaite par les pointages.
        if {"check_in", "check_out"} & vals.keys() and not self.env.context.get("his_rebuild"):
            vals = {**vals, "his_from_punches": False}
        return super().write(vals)
