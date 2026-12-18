# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_mascot_guide_pdf = fields.Binary(related="company_id.his_mascot_guide_pdf", readonly=False)
    his_mascot_guide_filename = fields.Char(related="company_id.his_mascot_guide_filename", readonly=False)
    his_mascot_fallback_id = fields.Many2one(
        "his.mascot.answer",
        string="Fallback answer",
        default=lambda self: self.env.ref("his_mascot.answer_fallback", raise_if_not_found=False),
        domain=[("kind", "=", "fallback")],
    )
    his_mascot_fallback_message = fields.Text(
        related="his_mascot_fallback_id.answer", readonly=False, string="Message when she has no answer"
    )
