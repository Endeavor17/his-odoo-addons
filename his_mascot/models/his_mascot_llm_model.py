# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.tools.misc import format_datetime

REASONS = [
    ("timeout", "No reply in time"),
    ("overloaded", "Overloaded"),
    ("refused", "Refused the request"),
    ("rate_limited", "Too many requests"),
    ("key_refused", "Key refused"),
    ("unreachable", "Provider unreachable"),
]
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
