from odoo import fields, models


class HisHrPayItem(models.Model):
    _name = "his.hr.pay.item"
    _description = "Pay Item"
    _order = "sequence, id"

    code = fields.Char(required=True)
    name = fields.Char(required=True, translate=True)
    unit = fields.Selection(
        [("days", "Days"), ("hours", "Hours"), ("minutes", "Minutes")], required=True, default="days"
    )
    rubric_code = fields.Char(
        string="PC Paie Rubric", help="The rubric code PC Paie expects for this item. To fill by payroll."
    )
    overtime_rate = fields.Float(help="For overtime items: the rate of the overtime rule (1.5 = +50 %).")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _his_code_uniq = models.Constraint("UNIQUE(code)", "A pay item with this code already exists.")
