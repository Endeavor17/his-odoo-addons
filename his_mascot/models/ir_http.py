# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        info = super().session_info()
        if info.get("is_internal_user"):
            info["his_mascot"] = {"has_guide": bool(self.env.company.sudo().his_mascot_guide_pdf), "llm": False}
        return info
