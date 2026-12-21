from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    # Nom et adresse en arabe des documents imprimes (contrats academiques, documents RH) : ici, sous
    # his_hr_academic et his_hr_documents qui les lisent tous deux (deplaces de his_hr_academic le 2026-12-21).
    his_name_ar = fields.Char(string="Name (Arabic)")
    his_address_ar = fields.Char(string="Address (Arabic)")
