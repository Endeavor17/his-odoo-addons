# Part of Odoo. See LICENSE file for full copyright and licensing details.
import logging

from odoo import api, fields, models
from odoo.tools.misc import format_datetime

from ..tools import llm

REASONS = [
    ("timeout", "No reply in time"),
    ("overloaded", "Overloaded"),
    ("refused", "Refused the request"),
    ("rate_limited", "Too many requests"),
    ("key_refused", "Key refused"),
    ("unreachable", "Provider unreachable"),
]
_logger = logging.getLogger(__name__)

LIST_TIMEOUT = 10
MARK_FIELDS = {"down_until": False, "down_since": False, "down_reason": False, "missing": False}


class HisMascotLlmModel(models.Model):
    """La liste courte des modeles, dans l'ordre : le premier qui marche repond. Ni texte ni personne ici."""

    _name = "his.mascot.llm.model"
    _description = "Mascot language model"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    name = fields.Char("Model", required=True, help="The provider's model id, e.g. qwen/qwen4-35b-a3b.")
    down_until = fields.Datetime("Skipped until", readonly=True)
    down_since = fields.Datetime("Failing since", readonly=True)
    down_reason = fields.Selection(REASONS, "Reason", readonly=True)
    missing = fields.Boolean(
        "Not in the provider's list", readonly=True, help="Set by the hourly check of the provider's model list."
    )
    status = fields.Char(compute="_compute_status")

    _name_unique = models.Constraint("UNIQUE(name)", "A model is listed only once.")

    @api.depends("down_until", "down_since", "down_reason", "missing")
    def _compute_status(self):
        now = fields.Datetime.now()
        labels = dict(self._fields["down_reason"]._description_selection(self.env))
        for record in self:
            since = format_datetime(self.env, record.down_since, dt_format="dd/MM HH:mm") if record.down_since else ""
            reason = labels.get(record.down_reason, "")
            if record.missing:
                record.status = self.env._("Not in the provider's list")
            elif record.down_until and record.down_until > now:
                record.status = self.env._("Down since %(since)s: %(reason)s", since=since, reason=reason)
            elif record.down_since:
                record.status = self.env._("Retrying (failing since %(since)s: %(reason)s)", since=since, reason=reason)
            else:
                record.status = self.env._("Working")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name"):
                vals["name"] = vals["name"].strip()
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("name"):
            # un autre modele : son passe ne compte pas
            vals = {**vals, **MARK_FIELDS, "name": vals["name"].strip()}
        return super().write(vals)

    @api.model
    def _usable(self):
        """Les modeles a essayer, dans l'ordre. Lu en sudo pour tout le monde, jamais mis en cache : les marques
        sont ecrites en SQL depuis un autre curseur, qui ne previent pas les autres workers."""
        now = fields.Datetime.now()
        return (
            self.sudo()
            .search([("missing", "=", False)])
            .filtered(lambda record: not record.down_until or record.down_until <= now)
        )

    @api.model
    def _clear_marks(self):
        self.sudo().search([]).write(MARK_FIELDS)

    @api.model
    def _mark(self, ids, reason, minutes):
        """Saute ces modeles pendant `minutes`, dans une transaction a part validee tout de suite : la marque tient
        meme si la requete echoue, et une personne sans droits peut la poser. Une ligne verrouillee (un admin qui
        enregistre, la tache horaire) est sautee, jamais attendue : une marque manquee ne coute rien. Ni write_uid
        ni write_date : la marque ne dit pas qui a pose la question."""
        with self.env.registry.cursor() as cr:
            cr.execute(
                """WITH t AS (SELECT (now() AT TIME ZONE 'UTC') + make_interval(mins => %(minutes)s) AS until)
                   UPDATE his_mascot_llm_model m
                      SET down_reason = CASE WHEN m.down_until > t.until THEN m.down_reason ELSE %(reason)s END,
                          down_until = GREATEST(m.down_until, t.until),
                          down_since = COALESCE(m.down_since, now() AT TIME ZONE 'UTC')
                     FROM t
                    WHERE m.id IN (SELECT id FROM his_mascot_llm_model WHERE id = ANY(%(ids)s) FOR UPDATE SKIP LOCKED)
                RETURNING m.name""",
                {"minutes": minutes, "reason": reason, "ids": list(ids)},
            )
            names = sorted(row[0] for row in cr.fetchall())
        if names:
            # le nom du modele et le motif seulement : ni le message, ni la reponse
            _logger.info("Mascot model %s marked down: %s", names, reason)

    @api.model
    def _clear(self, ids):
        """Le modele a repondu : il remarche. Meme transaction a part, memes lignes verrouillees sautees."""
        with self.env.registry.cursor() as cr:
            cr.execute(
                # une reponse prouve aussi que la cle, la limite et le reseau vont bien : les marques du fournisseur
                # tombent partout, sinon une ligne jamais essayee resterait « en echec » des jours
                """UPDATE his_mascot_llm_model SET down_until = NULL, down_since = NULL, down_reason = NULL
                    WHERE id IN (SELECT id FROM his_mascot_llm_model
                                  WHERE id = ANY(%s) OR down_reason = ANY(%s) FOR UPDATE SKIP LOCKED)""",
                [list(ids), list(llm.PROVIDER_LEVEL)],
            )

    @api.model
    def _cron_check_models(self):
        """Toutes les heures : un modele retire du catalogue du fournisseur est saute jusqu'a son retour. Rien ne
        change si la liste n'a pas pu etre lue : un fournisseur sans /models n'est jamais puni."""
        config = self.env["his.mascot.pipeline"]._llm_config()
        if not config:
            return
        listed = llm.list_models(config["base_url"], config["api_key"], LIST_TIMEOUT)
        if listed is None:
            return
        for record in self.sudo().search([]):
            missing = record.name not in listed
            if record.missing != missing:
                record.write({"missing": missing})
