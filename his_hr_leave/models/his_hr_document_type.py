from odoo import fields, models


class HisHrDocumentType(models.Model):
    _inherit = "his.hr.document.type"

    employee_visible = fields.Boolean(
        string="Visible to the Employee", help="The employee reads their own documents of this type."
    )
    payroll_visible = fields.Boolean(
        string="Visible to Payroll", help="HR Payroll reads these documents even when Sensitive (Adm. 26)."
    )
