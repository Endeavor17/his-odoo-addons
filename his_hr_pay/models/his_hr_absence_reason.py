from odoo import fields, models


class HisHrAbsenceReason(models.Model):
    _inherit = "his.hr.absence.reason"

    his_pay_item_id = fields.Many2one(
        "his.hr.pay.item", string="Pay Item", help="Where an accepted absence with this reason goes on the pay sheet."
    )
