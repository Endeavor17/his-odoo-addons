# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""L'interim date (grille de delegation du 2026-12-09).

Pendant l'absence du titulaire, le remplacant recoit les roles choisis, pour
les dates de la designation ecrite. La synchronisation des droits les compte
comme legitimes (pas d'ecart d'acces) ; a la fin, ils repartent seuls.
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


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
        compute="_compute_role_ids",
        store=True,
        readonly=False,
        help="By default, the roles of the holder's job position.",
    )
    date_from = fields.Date(string="From", required=True, tracking=True)
    date_to = fields.Date(string="To", required=True, tracking=True)
    designation = fields.Binary(string="Written Designation", attachment=True)
    designation_name = fields.Char(string="Designation File Name")
    note = fields.Text()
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

    @api.constrains("date_from", "date_to", "holder_id", "standin_id")
    def _check_dates_and_people(self):
        for record in self:
            if record.date_to < record.date_from:
                raise ValidationError(_("The stand-in ends before it starts."))
            if record.holder_id == record.standin_id:
                raise ValidationError(_("A person cannot stand in for themselves."))

    def _his_resync(self):
        (self.holder_id | self.standin_id).sudo()._his_reconcilier_compte()

    def action_activate(self):
        today = fields.Date.context_today(self)
        for record in self:
            if record.state != "draft":
                raise UserError(_("Only a draft stand-in can be activated."))
            if not record.designation:
                raise UserError(_("Attach the written designation before activating the stand-in."))
            if record.date_to < today:
                raise UserError(_("This stand-in is already over: correct its dates."))
            record.state = "active" if record.date_from <= today else "scheduled"
            record.message_subscribe(partner_ids=(record.holder_id | record.standin_id).partner_id.ids)
            record.message_post(body=_("Stand-in %s.", dict(self._fields["state"].selection)[record.state]))
        self._his_resync()
        return True

    def action_end(self):
        self.filtered(lambda r: r.state in ("scheduled", "active")).write({"state": "ended"})
        self._his_resync()
        return True

    def action_cancel(self):
        self.filtered(lambda r: r.state in ("draft", "scheduled")).write({"state": "cancelled"})
        self._his_resync()
        return True

    @api.model
    def _cron_sync(self):
        """Chaque jour : demarre les interims programmes, termine ceux qui sont echus."""
        today = fields.Date.context_today(self)
        starting = self.search([("state", "=", "scheduled"), ("date_from", "<=", today), ("date_to", ">=", today)])
        ending = self.search([("state", "in", ("scheduled", "active")), ("date_to", "<", today)])
        starting.write({"state": "active"})
        ending.write({"state": "ended"})
        (starting | ending)._his_resync()

    @api.model
    def _his_groups_for(self, user):
        """Les groupes que `user` tient aujourd'hui en remplacement."""
        records = self.sudo().search([("standin_id", "=", user.id), ("state", "=", "active")])
        return records.role_ids.group_ids

    @api.model
    def _his_active_for(self, user, when):
        """L'interim actif de `user` a l'instant `when` (vide s'il n'en a pas)."""
        day = fields.Date.to_date(when)
        return self.sudo().search(
            [
                ("standin_id", "=", user.id),
                ("state", "=", "active"),
                ("date_from", "<=", day),
                ("date_to", ">=", day),
            ],
            limit=1,
        )
