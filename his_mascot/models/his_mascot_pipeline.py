# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)

MAX_CHARS = 500
JOKE_DELAY_MS = 3000
FALLBACK = _lt(
    "Please excuse my ignorance, the Digital Transformation team is working on adding more "
    "intelligence to me once capacity allows it."
)
JOKE = (
    _lt("Noted. I am filing a report to Mr Bounoua, CIO, with HR in copy..."),
    _lt("...fine, this time I will say nothing."),
)


DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
# (parametre, defaut) des reglages entiers du modele
INT_PARAMS = {
    "timeout": ("llm_timeout", 8),
    "max_tokens": ("llm_max_tokens", 300),
    "hourly": ("llm_user_hourly_limit", 20),
    "daily": ("llm_daily_cap", 500),
    "concurrent": ("llm_max_concurrent", 2),
}


def url_allowed(url):
    return (url or "").strip().startswith(("http://", "https://"))


def _int(value, default):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


class HisMascotPipeline(models.AbstractModel):
    """Repond a un message, dans cet ordre : vide ou trop long, gros mot, reponse scriptee, repli.

    Le message n'est jamais journalise, stocke ni transmis : il est lu ici et oublie.
    """

    _name = "his.mascot.pipeline"
    _description = "Mascot message pipeline"

    @api.model
    def _reply(self, text):
        text = text if isinstance(text, str) else ""
        if not text.strip() or len(text) > MAX_CHARS:
            return self._fallback()
        if self.env["his.mascot.badword"]._matches(text):
            # une blague : aucun journal, aucun compteur, personne n'est prevenu
            return {"kind": "joke", "messages": [self.env._(line) for line in JOKE], "delay": JOKE_DELAY_MS}
        answer = self.env["his.mascot.answer"]._match(text)
        if answer:
            return {
                "kind": "scripted",
                "text": answer.answer,
                "link_url": answer.link_url or False,
                "link_label": answer.link_label or False,
                "tour_step_id": answer.tour_step_id.id or False,
            }
        return self._fallback()

    @api.model
    def _llm_config(self):
        """Les reglages du modele, ou None s'il est eteint ou incomplet. Jamais envoye au navigateur."""
        icp = self.env["ir.config_parameter"].sudo()
        base_url = (icp.get_param("his_mascot.llm_base_url", DEFAULT_BASE_URL) or "").strip()
        model = (icp.get_param("his_mascot.llm_model") or "").strip()
        if not icp.get_param("his_mascot.llm_enabled") or not model or not url_allowed(base_url):
            return None
        config = {"base_url": base_url, "api_key": icp.get_param("his_mascot.llm_api_key") or "", "model": model}
        for name, (key, default) in INT_PARAMS.items():
            config[name] = _int(icp.get_param(f"his_mascot.{key}"), default)
        return config

    @api.model
    def _llm_on_for(self, user):
        if not self._llm_config():
            return False
        groups = self.env.company.sudo().his_mascot_llm_group_ids
        return bool(groups & user.sudo().all_group_ids)

    @api.model
    def _fallback(self):
        record = self.env.ref("his_mascot.answer_fallback", raise_if_not_found=False)
        text = record.sudo().answer if record else ""
        return {"kind": "fallback", "text": text or self.env._(FALLBACK)}
