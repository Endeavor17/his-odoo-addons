from odoo import fields, models


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    his_from_punches = fields.Boolean(
        string="From Turnstiles", readonly=True, help="Rebuilt from the turnstile punches of the work day."
    )
    his_work_date = fields.Date(string="Work Day", readonly=True, index=True)
