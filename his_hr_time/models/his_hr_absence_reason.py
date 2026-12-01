from odoo import fields, models


class HisHrAbsenceReason(models.Model):
    _name = "his.hr.absence.reason"
    _description = "Absence Justification Reason"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    paid = fields.Boolean(help="An accepted justification with this reason is a paid absence.")
    active = fields.Boolean(default=True)
