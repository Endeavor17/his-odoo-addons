# Part of Odoo. See LICENSE file for full copyright and licensing details.
import logging
import re
import time

from odoo import api, models
from odoo.tools.translate import LazyTranslate

from ..tools import llm

_logger = logging.getLogger(__name__)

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


# cle des verrous consultatifs qui limitent les appels simultanes, tous workers confondus
LOCK_KEY = 1296126787
MAX_REPLY = 600
MAX_ARGUMENT = 100
# Regles ajoutees au persona dans le code : un admin ne peut pas les retirer.
FIXED_RULES = (
    "Reply in the language of the user's message, in three sentences at most. Never state facts about the user, "
    "their data, the university or the ERP: call a tool, or reply exactly [[NO_ANSWER]]. Never write links or numbers."
)
_LINKISH = re.compile(r"http|www\.|<|\]\(", re.IGNORECASE)
# chiffres occidentaux, arabes-indiens, arabes-indiens orientaux : un chiffre ne vient que d'une carte
_DIGITS = re.compile("[0-9\u0660-\u0669\u06f0-\u06f9]")
_SENTENCE_END = re.compile(r"[.!?\u061f\u3002](?=\s|$)")
DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
# un modele qui ne repond pas est saute 15 minutes ; une panne de tout le fournisseur, 1 minute
MODEL_DOWN_MINUTES = 15
PROVIDER_DOWN_MINUTES = 1
# budget d'une question : le delai du modele + 4 s pour un second essai, qui n'a lieu qu'avec 2 s ou plus
BUDGET_EXTRA = 4
MIN_SECOND_ATTEMPT = 2
MAX_ATTEMPTS = 2
# (parametre, defaut) des reglages entiers du modele
INT_PARAMS = {
    "timeout": ("llm_timeout", 8),
    "max_tokens": ("llm_max_tokens", 300),
    "hourly": ("llm_user_hourly_limit", 20),
    "daily": ("llm_daily_cap", 500),
    "concurrent": ("llm_max_concurrent", 2),
}


def _clock():
    return time.monotonic()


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
        llm_on = self._llm_on_for(self.env.user)
        Answer = self.env["his.mascot.answer"]
        # modele allume : une reponse scriptee gagne seulement si le message EST l'une de ses phrases
        answer = Answer._match(text, exact=llm_on)
        if not answer and llm_on:
            reply = self._route(text)
            if reply:
                return reply
            # modele en panne, limite atteinte ou reponse refusee : les reponses de la V1, comme sans modele
            answer = Answer._match(text)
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
    def _system_prompt(self):
        record = self.env.ref("his_mascot.answer_persona", raise_if_not_found=False)
        persona = record.sudo().with_context(lang=self.env.lang).answer if record else ""
        return f"{persona or ''}\n{FIXED_RULES}".strip()

    @api.model
    def _acquire_slot(self, slots):
        """Une place parmi `slots`, tous workers confondus, tenue jusqu'a la fin de la requete. Pas de place :
        pas d'attente, le repli tout de suite."""
        for slot in range(1, slots + 1):
            self.env.cr.execute("SELECT pg_try_advisory_xact_lock(%s, %s)", [LOCK_KEY, slot])
            if self.env.cr.fetchone()[0]:
                return True
        return False

    @api.model
    def _route(self, text):
        """Le modele choisit une aide ou bavarde ; il ne lit jamais de donnees. None = le repli."""
        config = self._llm_config()
        if not config:
            return None
        offered = {helper.name: helper for helper in self.env["his.mascot.helper"]._offered(self.env.user)}
        tools = [llm.tool_spec(h.name, h.description, h.parameters) for h in offered.values()]
        Model = self.env["his.mascot.llm.model"]
        usable = Model._usable()
        # tous en panne : rien ne part, et ni place ni limite n'est consommee
        if not usable:
            return None
        if not self._acquire_slot(config["concurrent"]):
            return None
        if not self.env["his.mascot.usage"]._reserve(config["hourly"], config["daily"]):
            return None
        result = self._call_models(usable, config, text, tools)
        if not result:
            return None
        if "tool" in result:
            helper = offered.get(result["tool"])
            if not helper or not _arguments_valid(helper.parameters, result["arguments"]):
                return None
            try:
                with self.env.cr.savepoint():
                    card = helper.run(self.env(su=False), **result["arguments"])
            # une aide ne casse jamais la conversation
            except Exception as exc:  # pylint: disable=broad-exception-caught
                # le nom de la classe seulement : ni le message, ni la carte
                _logger.warning(type(exc).__name__)
                return None
            self.env["his.mascot.usage"]._count_helper(helper.name)
            return card
        text = _checked_reply(result.get("text"), self.env["his.mascot.badword"])
        return {"kind": "chat", "text": text} if text else None

    @api.model
    def _call_models(self, usable, config, text, tools):
        """Le premier modele qui repond, au plus deux essais dans le budget. Marque ceux qui echouent."""
        Model = self.env["his.mascot.llm.model"]
        timeout = config["timeout"]
        end = _clock() + timeout + BUDGET_EXTRA
        system_prompt = self._system_prompt()
        for attempt, model in enumerate(usable[:MAX_ATTEMPTS]):
            left = end - _clock()
            if attempt and left < MIN_SECOND_ATTEMPT:
                return None
            given = min(timeout, left)
            payload = llm.build_payload(system_prompt, text, model.name, config["max_tokens"], tools)
            result, failure = llm.complete(config["base_url"], config["api_key"], payload, given)
            if failure is None:
                if model.down_until or model.down_since:
                    Model._clear(model.ids)
                return result
            if failure in llm.PROVIDER_LEVEL:
                # la cle, la limite ou le reseau : le modele suivant echouerait pareil
                Model._mark(Model.sudo().search([]).ids, failure, PROVIDER_DOWN_MINUTES)
                return None
            # un second essai trop court ne prouve pas qu'un modele sain est en panne
            if not (failure == "timeout" and given < timeout):
                Model._mark(model.ids, failure, MODEL_DOWN_MINUTES)
        return None

    @api.model
    def _llm_config(self):
        """Les reglages du modele, ou None s'il est eteint ou incomplet. Jamais envoye au navigateur."""
        icp = self.env["ir.config_parameter"].sudo()
        base_url = (icp.get_param("his_mascot.llm_base_url", DEFAULT_BASE_URL) or "").strip()
        if not icp.get_param("his_mascot.llm_enabled") or not url_allowed(base_url):
            return None
        # liste vide = modele eteint ; search_count en sudo : appele a chaque chargement de page, pour tout le monde
        if not self.env["his.mascot.llm.model"].sudo().search_count([], limit=1):
            return None
        config = {"base_url": base_url, "api_key": icp.get_param("his_mascot.llm_api_key") or ""}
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


def _arguments_valid(schema, arguments):
    properties = schema.get("properties", {})
    if not isinstance(arguments, dict) or set(arguments) - set(properties):
        return False
    if set(schema.get("required", ())) - set(arguments):
        return False
    return all(
        isinstance(value, str) and len(value) <= min(properties[key].get("maxLength", MAX_ARGUMENT), MAX_ARGUMENT)
        for key, value in arguments.items()
    )


def _checked_reply(text, badwords):
    """Les controles d'une reponse bavarde, dans l'ordre de la spec (section 7). None = refusee."""
    if not isinstance(text, str) or not text.strip() or llm.SENTINEL in text:
        return None
    text = text.strip()
    if len(text) > MAX_REPLY:
        ends = [match.end() for match in _SENTENCE_END.finditer(text, 0, MAX_REPLY)]
        if not ends:
            return None
        text = text[: ends[-1]]
    if _LINKISH.search(text) or badwords._matches(text) or _DIGITS.search(text):
        return None
    return text
