from odoo import fields, models


class HisHrOvertimeReason(models.Model):
    """Liste fermee des motifs d'heures supplementaires (politique interne §2.3)."""

    _name = "his.hr.overtime.reason"
    _description = "Overtime Reason"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
