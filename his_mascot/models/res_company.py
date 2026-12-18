# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
import binascii

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    his_mascot_guide_pdf = fields.Binary("Guide (PDF)", attachment=True)
    his_mascot_guide_filename = fields.Char("Guide file name")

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
