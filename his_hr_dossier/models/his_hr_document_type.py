from odoo import fields, models

CONFIDENTIALITY = [
    ("public", "Public"),
    ("hr", "HR"),
    ("hr_restricted", "HR Restricted"),
    ("sensitive", "Sensitive"),
]


class HisHrDocumentType(models.Model):
    _name = "his.hr.document.type"
    _description = "HR Document Type"
    _order = "stage, sequence, name"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    confidentiality = fields.Selection(CONFIDENTIALITY, required=True, default="hr")
    medical = fields.Boolean(help="Medical document: HR Administration reads it even when Sensitive.")
    retention_months = fields.Integer(
        string="Retention (months)", help="Kept this long after it was checked. 0: kept indefinitely."
    )
    stage = fields.Selection(
        [("hiring", "Hiring"), ("contract", "Contract"), ("departure", "Departure")], required=True, default="hiring"
    )
    contract_type_ids = fields.Many2many(
        "hr.contract.type", string="Contract Types", help="Required for these contract types. Empty: for all."
    )
    active = fields.Boolean(default=True)
