# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .his_mascot_pipeline import DEFAULT_BASE_URL, url_allowed

KEY_PARAM = "his_mascot.llm_api_key"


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

    # --- Modele (V3) : il choisit une aide, il ne lit jamais de donnees ---
    his_mascot_llm_enabled = fields.Boolean(
        "Use a language model", config_parameter="his_mascot.llm_enabled", groups="base.group_system"
    )
    his_mascot_llm_base_url = fields.Char(
        "Endpoint",
        config_parameter="his_mascot.llm_base_url",
        default=DEFAULT_BASE_URL,
        groups="base.group_system",
    )
    # Pas un champ config_parameter : get_values ne le remplit jamais, la cle ne revient pas au navigateur.
    his_mascot_llm_api_key = fields.Char("API key", groups="base.group_system")
    his_mascot_llm_key_set = fields.Boolean(
        "Key stored", compute="_compute_his_mascot_llm_key_set", groups="base.group_system"
    )
    his_mascot_llm_timeout = fields.Integer(
        "Deadline (seconds)", config_parameter="his_mascot.llm_timeout", default=8, groups="base.group_system"
    )
    his_mascot_llm_max_tokens = fields.Integer(
        "Reply length (tokens)", config_parameter="his_mascot.llm_max_tokens", default=300, groups="base.group_system"
    )
    his_mascot_llm_user_hourly_limit = fields.Integer(
        "Messages per person per hour",
        config_parameter="his_mascot.llm_user_hourly_limit",
        default=20,
        groups="base.group_system",
    )
    his_mascot_llm_daily_cap = fields.Integer(
        "Messages per day, everyone",
        config_parameter="his_mascot.llm_daily_cap",
        default=500,
        groups="base.group_system",
    )
    his_mascot_llm_max_concurrent = fields.Integer(
        "Calls at the same time",
        config_parameter="his_mascot.llm_max_concurrent",
        default=2,
        groups="base.group_system",
    )
    his_mascot_llm_group_ids = fields.Many2many(
        related="company_id.his_mascot_llm_group_ids", readonly=False, groups="base.group_system"
    )
    his_mascot_persona_id = fields.Many2one(
        "his.mascot.answer",
        string="Persona record",
        default=lambda self: self.env.ref("his_mascot.answer_persona", raise_if_not_found=False),
        domain=[("kind", "=", "persona")],
    )
    his_mascot_persona = fields.Text(related="his_mascot_persona_id.answer", readonly=False, string="Persona")

    def _compute_his_mascot_llm_key_set(self):
        stored = bool(self.env["ir.config_parameter"].sudo().get_param(KEY_PARAM))
        for settings in self:
            settings.his_mascot_llm_key_set = stored

    @api.constrains("his_mascot_llm_base_url")
    def _check_his_mascot_llm_base_url(self):
        for settings in self:
            if settings.his_mascot_llm_base_url and not url_allowed(settings.his_mascot_llm_base_url):
                raise ValidationError(self.env._("The endpoint must start with http:// or https://."))

    def set_values(self):
        icp = self.env["ir.config_parameter"].sudo()
        before = (bool(icp.get_param("his_mascot.llm_enabled")), icp.get_param("his_mascot.llm_base_url") or "")
        res = super().set_values()
        key = (self.his_mascot_llm_api_key or "").strip()
        if key:
            # champ vide = garder la cle deja enregistree
            icp.set_param(KEY_PARAM, key)
        after = (bool(icp.get_param("his_mascot.llm_enabled")), icp.get_param("his_mascot.llm_base_url") or "")
        if key or before != after:
            # la cle ou l'adresse corrigee : un admin ne doit pas voir « en panne » jusqu'a 15 minutes
            self.env["his.mascot.llm.model"]._clear_marks()
        if self.his_mascot_llm_api_key:
            # la table temporaire des reglages ne garde pas la cle jusqu'au nettoyage
            self.env.cr.execute(
                "UPDATE res_config_settings SET his_mascot_llm_api_key = NULL WHERE id IN %s", [tuple(self.ids)]
            )
            self.invalidate_recordset(["his_mascot_llm_api_key"])
        return res

    def action_his_mascot_clear_llm_key(self):
        # sans sudo : une methode publique, appelable en RPC sur un enregistrement vide ; les parametres
        # systeme ne s'ouvrent qu'aux administrateurs, qui seuls peuvent donc retirer la cle
        self.env["ir.config_parameter"].set_param(KEY_PARAM, False)
        self.env["his.mascot.llm.model"]._clear_marks()
        return {"type": "ir.actions.client", "tag": "reload"}
