from odoo import fields, models


class HrVersion(models.Model):
    _inherit = "hr.version"

    his_on_pay_sheet = fields.Boolean(
        string="On Monthly Pay Sheet",
        default=True,
        groups="hr.group_hr_user",
        help="Switch off for staff paid outside the monthly sheet (hourly-paid teachers).",
    )
