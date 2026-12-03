from odoo import fields, models


class HisHrHiring(models.Model):
    _inherit = "his.hr.hiring"

    # Cout de recrutement du remplacant (Rec. 44) : facultatif, lu par le rapport de turnover.
    his_recruitment_cost = fields.Monetary(string="Recruitment Cost", groups="hr.group_hr_user")
    his_replaced_employee_id = fields.Many2one(
        "hr.employee", string="Replaces", groups="hr.group_hr_user", help="The departed employee this hiring replaces."
    )
