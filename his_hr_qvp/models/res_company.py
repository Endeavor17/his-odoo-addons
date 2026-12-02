from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    # Eteints par defaut (Loi 18-07, Rec. 43) : la RH les allume apres avoir informe le personnel.
    his_hr_qvp_enabled = fields.Boolean(string="QVP Campaigns")
    his_hr_retention_enabled = fields.Boolean(string="Retention Alerts")
