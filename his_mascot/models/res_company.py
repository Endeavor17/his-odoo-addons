# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
import binascii

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    # Lu par la route et par session_info en sudo : rien a exposer au portail par l'ORM.
    his_mascot_guide_pdf = fields.Binary("Guide (PDF)", attachment=True, groups="base.group_user")
    his_mascot_guide_filename = fields.Char("Guide file name")
    # Vide = personne : allumer le modele exige de choisir un groupe pilote.
    his_mascot_llm_group_ids = fields.Many2many(
        "res.groups",
        "his_mascot_llm_group_rel",
        "company_id",
        "group_id",
        string="Who may use the model",
        groups="base.group_system",
    )

    def _his_mascot_has_guide(self):
        # bin_size : la taille suffit, sans lire ni encoder le PDF a chaque chargement de page
        return bool(self.sudo().with_context(bin_size=True).his_mascot_guide_pdf)

    @api.constrains("his_mascot_guide_pdf")
    def _check_his_mascot_guide_pdf(self):
        for company in self.with_context(bin_size=False):
            data = company.his_mascot_guide_pdf
            if not data:
                continue
            try:
                head = base64.b64decode(data[:16])
            except (binascii.Error, ValueError):
                head = b""
            if not head.startswith(b"%PDF-"):
                raise ValidationError(self.env._("The guide must be a PDF file."))
