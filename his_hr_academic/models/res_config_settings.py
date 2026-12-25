from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    # Contact montre aux enseignants dans leur espace. Pas de prefixe his_hr_ : l'administration RH
    # enregistre tous les reglages qui le portent (his_hr_dossier), celui-ci reste a l'administrateur.
    his_teacher_contact_name = fields.Char(string="Contact Name", config_parameter="his_hr_academic.contact_name")
    his_teacher_contact_phone = fields.Char(string="Contact Phone", config_parameter="his_hr_academic.contact_phone")
    his_teacher_contact_whatsapp = fields.Char(
        string="Contact WhatsApp", config_parameter="his_hr_academic.contact_whatsapp"
    )
    his_teacher_contact_email = fields.Char(string="Contact E-mail", config_parameter="his_hr_academic.contact_email")
