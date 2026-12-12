from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    # Bloc "institution" des contrats d'enseignement (HR-04/05/06), en arabe comme les contrats.
    his_name_ar = fields.Char(string="Name (Arabic)")
    his_address_ar = fields.Char(string="Address (Arabic)")
    his_accreditation_number = fields.Char(string="Accreditation Number")
    his_accreditation_date = fields.Date(string="Accreditation Date")
