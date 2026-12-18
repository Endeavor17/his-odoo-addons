# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResUsersSettings(models.Model):
    # Sur res.users.settings et pas res.users : regle "son propre enregistrement" deja en place,
    # envoye au navigateur au chargement, et aucun risque pour la caisse (HANDOFF, piege 3).
    _inherit = "res.users.settings"

    his_mascot_onboarding_done = fields.Boolean("Mascot welcome done")
    his_mascot_display = fields.Selection(
        [("shown", "Shown"), ("minimized", "Minimised"), ("hidden", "Hidden")],
        string="Mascot display",
        default="shown",
    )
