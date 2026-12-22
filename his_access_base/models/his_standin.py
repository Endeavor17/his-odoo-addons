# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""L'interim date (grille de delegation du 2026-12-09).

Pendant l'absence du titulaire, le remplacant recoit les roles choisis, pour
les dates de la designation ecrite. La synchronisation des droits les compte
comme legitimes (pas d'ecart d'acces) ; a la fin, ils repartent seuls.
"""

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import html2plaintext

from .separation import check_new_pairs, pairs_held

_logger = logging.getLogger(__name__)

# Pose dans le contexte par les boutons et le cron : un objet, qu'un appel RPC ne peut pas fournir.
BY_BUTTON = object()
# Fixes une fois l'interim active : les changer laisserait des droits a l'ancien interimaire.
LOCKED_FIELDS = {"holder_id", "standin_id", "role_ids", "designation", "designation_name"}


class HisStandin(models.Model):
    _name = "his.standin"
    _description = "Stand-In"
    _inherit = ["mail.thread"]
    _order = "date_from desc, id desc"

    holder_id = fields.Many2one("res.users", string="Holder", required=True, tracking=True)
    standin_id = fields.Many2one("res.users", string="Stand-In", required=True, tracking=True)
    role_ids = fields.Many2many(
        "his.role",
        string="Roles",
        domain=[("kind", "=", "employee")],
        compute="_compute_role_ids",
        store=True,
        readonly=False,
        help="By default, the roles of the holder's job position.",
    )
    date_from = fields.Date(string="From", required=True, tracking=True)
    date_to = fields.Date(string="To", required=True, tracking=True)
    designation = fields.Binary(string="Written Designation", attachment=True)
    designation_name = fields.Char(string="Designation File Name")
    # Le motif de l'absence peut s'y ecrire : pour qui donne les droits, pas pour qui relit les interims.
    note = fields.Text(groups="base.group_erp_manager")
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("scheduled", "Scheduled"),
            ("active", "Active"),
            ("ended", "Ended"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        readonly=True,
        tracking=True,
    )

    @api.depends("holder_id")
    def _compute_role_ids(self):
        for record in self:
            job = record.holder_id.sudo().employee_ids[:1].job_id
            record.role_ids = job.role_ids if job else False

    @api.constrains("date_from", "date_to", "holder_id", "standin_id", "role_ids")
    def _check_dates_and_people(self):
        for record in self:
            if record.date_to < record.date_from:
                raise ValidationError(_("The stand-in ends before it starts."))
            if record.holder_id == record.standin_id:
                raise ValidationError(_("A person cannot stand in for themselves."))
            for user in record.holder_id | record.standin_id:
                if user.share or (user.sudo().his_account_type or "employee") != "employee":
                    raise ValidationError(_("%s is not an employee account: no stand-in.", user.name))
            post_roles = record.holder_id.sudo().employee_ids[:1].job_id.role_ids
            if record.role_ids - post_roles:
                raise ValidationError(_("A stand-in only receives roles of the holder's job position."))

    @api.model_create_multi
    def create(self, vals_list):
        # Toujours un brouillon, dit ici : ni les valeurs, ni le contexte, ni un defaut personnel n'y changent rien.
        return super().create([{**vals, "state": "draft"} for vals in vals_list])

    def write(self, vals):
        if "state" in vals and self.env.context.get("his_standin_state") is not BY_BUTTON:
            raise UserError(_("The status of a stand-in changes only through its buttons."))
        if LOCKED_FIELDS & set(vals) and self.filtered(lambda r: r.state != "draft"):
            raise UserError(
                _("Once activated, a stand-in keeps its people, roles and designation: end it and create another.")
            )
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft_or_cancelled(self):
        if self.filtered(lambda r: r.state not in ("draft", "cancelled")):
            raise UserError(_("End or cancel the stand-in instead of deleting it."))

    def _his_set_state(self, state):
        self.with_context(his_standin_state=BY_BUTTON).write({"state": state})

    def _his_notify(self):
        """Message au titulaire et a l'interimaire (abonnes) : ils ne lisent pas la fiche."""
        labels = dict(self._fields["state"]._description_selection(self.env))
        for record in self:
            record.message_post(
                body=_(
                    "Stand-in %(state)s: %(standin)s for %(holder)s, from %(start)s to %(end)s. Roles: %(roles)s.",
                    state=labels[record.state],
                    standin=record.standin_id.name,
                    holder=record.holder_id.name,
                    start=record.date_from,
                    end=record.date_to,
                    roles=", ".join(record.role_ids.mapped("name")) or "-",
                ),
                subtype_xmlid="mail.mt_comment",
            )

    def _his_check_separation(self):
        """Le remplacement ne cree pas un cumul que la politique d'acces interdit."""
        for record in self:
            user = record.standin_id.sudo()
            held = user.group_ids | user._his_groupes_attendus()
            check_new_pairs(self.env, user, pairs_held(self.env, held), held | record.role_ids.group_ids)

    def _his_resync(self):
        (self.holder_id | self.standin_id).sudo()._his_reconcilier_compte()

    def _his_give_back(self):
        """La fin ne fait que reprendre, a l'interimaire : elle n'ajoute rien, donc rien ne peut la refuser."""
        for user in self.standin_id.sudo():
            user._his_reconcilier_roles(user._his_groupes_attendus() & user.group_ids)
            user._his_controler_acces()

    def action_activate(self):
        today = fields.Date.context_today(self)
        for record in self:
            if record.state != "draft":
                raise UserError(_("Only a draft stand-in can be activated."))
            if not record.designation:
                raise UserError(_("Attach the written designation before activating the stand-in."))
            if record.date_to < today:
                raise UserError(_("This stand-in is already over: correct its dates."))
            record._his_check_separation()
            record._his_set_state("active" if record.date_from <= today else "scheduled")
            record.message_subscribe(partner_ids=(record.holder_id | record.standin_id).partner_id.ids)
        self._his_resync()
        self._his_notify()
        return True

    def action_end(self):
        ending = self.filtered(lambda r: r.state in ("scheduled", "active"))
        ending._his_set_state("ended")
        ending._his_give_back()
        ending._his_notify()
        return True

    def action_cancel(self):
        cancelled = self.filtered(lambda r: r.state in ("draft", "scheduled"))
        cancelled._his_set_state("cancelled")
        cancelled._his_give_back()
        return True

    @api.model
    def _cron_sync(self):
        """Chaque jour : demarre les interims programmes, termine ceux qui sont echus."""
        today = fields.Date.context_today(self)
        starting = self.search([("state", "=", "scheduled"), ("date_from", "<=", today), ("date_to", ">=", today)])
        ending = self.search([("state", "in", ("scheduled", "active")), ("date_to", "<", today)])
        # Les fins d'abord : elles rendent des droits. Puis un par un : un interim refuse n'arrete pas les autres.
        for records, state in [(ending, "ended"), (starting, "active")]:
            for record in records:
                try:
                    with self.env.cr.savepoint():
                        if state == "active":
                            record._his_check_separation()
                        record._his_set_state(state)
                        if state == "active":
                            record._his_resync()
                        else:
                            record._his_give_back()
                        record._his_notify()
                except UserError as error:
                    self.env.registry.clear_all_caches()  # le savepoint ne rend pas les groupes en memoire
                    _logger.warning("Stand-in %s not %s: %s", record.id, state, error)
                    if str(error) not in html2plaintext(record.message_ids[:1].body or ""):  # une fois, pas chaque jour
                        record.message_post(body=str(error), subtype_xmlid="mail.mt_comment")

    @api.model
    def _his_roles_for(self, user):
        """Les roles que `user` tient aujourd'hui en remplacement."""
        return self.sudo().search([("standin_id", "=", user.id), ("state", "=", "active")]).role_ids

    @api.model
    def _his_groups_for(self, user):
        """Les groupes que `user` tient aujourd'hui en remplacement."""
        return self._his_roles_for(user).group_ids
