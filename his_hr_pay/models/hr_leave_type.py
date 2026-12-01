from odoo import fields, models


class HrLeaveType(models.Model):
    _inherit = "hr.leave.type"

    his_pay_item_id = fields.Many2one(
        "his.hr.pay.item", string="Pay Item", help="Where this leave goes on the monthly pay sheet."
    )
