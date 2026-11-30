import logging
from datetime import timedelta

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

KINDS = [
    ("trial_end", "End of Probation"),
    ("contract_end", "End of Fixed-Term Contract"),
    ("cnas_filing", "CNAS Reduction Filing"),
    ("cnas_end", "End of CNAS Reduction"),
    ("cnas_exit", "CNAS Exit Declaration"),
    ("medical_visit", "Medical Visit"),
    ("document_expiry", "Document Expiry"),
]
OPEN_STATES = ("open", "alerted", "reminded", "escalated")


class HisHrDeadline(models.Model):
    """L'echeancier unique (W2-05 Δ1) : chaque obligation datee d'un salarie,
    creee et tenue a jour depuis sa source, jamais saisie a la main."""

    _name = "his.hr.deadline"
    _description = "HR Deadline"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date, id"

    name = fields.Char(compute="_compute_name")
    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="cascade")
    kind = fields.Selection(KINDS, required=True)
    date = fields.Date(required=True)
    res_model = fields.Char(string="Source Model", required=True, index=True)
    res_id = fields.Many2oneReference(string="Source", model_field="res_model", required=True, index=True)
    owner_id = fields.Many2one("res.users", string="Owner")
    alert_days = fields.Integer()
    reminder_days = fields.Integer()
    escalation_days = fields.Integer()
    state = fields.Selection(
        [
            ("open", "Open"),
            ("alerted", "Alerted"),
            ("reminded", "Reminded"),
            ("escalated", "Escalated"),
            ("done", "Done"),
            ("cancelled", "Cancelled"),
        ],
        default="open",
        required=True,
    )

    @api.depends("kind", "employee_id")
    def _compute_name(self):
        labels = dict(self._fields["kind"]._description_selection(self.env))
        for dl in self:
            dl.name = "%s - %s" % (labels.get(dl.kind, ""), dl.employee_id.name or "")

    # --- Alimentation -------------------------------------------------------

    @api.model
    def _his_param(self, key):
        return int(self.env["ir.config_parameter"].sudo().get_param("his_hr.%s" % key, 0) or 0)

    @api.model
    def _his_sync(
        self,
        source,
        kind,
        date,
        employee,
        owner=None,
        alert_days=None,
        reminder_days=None,
        escalation_days=None,
        skip_past=False,
    ):
        """Cree, deplace ou annule l'echeance (source, kind). Idempotent : la
        rappeler avec la meme date ne change rien, meme une fois traitee.
        skip_past : ne cree jamais une echeance deja passee (salarie reintegre)."""
        Deadline = self.sudo()
        key = [("res_model", "=", source._name), ("res_id", "=", source.id), ("kind", "=", kind)]
        current = Deadline.search([*key, ("state", "in", OPEN_STATES)], limit=1)
        if not date:
            current.action_cancel()
            return current
        if not current and Deadline.search_count([*key, ("state", "=", "done"), ("date", "=", date)]):
            return Deadline.browse()
        if not current and skip_past and date < fields.Date.today():
            return Deadline.browse()
        vals = {
            "date": date,
            "owner_id": (owner or (employee.company_id or self.env.company)._his_hr_user("admin")).id,
            "alert_days": self._his_param("deadline_alert_days") if alert_days is None else alert_days,
            "reminder_days": self._his_param("deadline_reminder_days") if reminder_days is None else reminder_days,
            "escalation_days": self._his_param("deadline_escalation_days")
            if escalation_days is None
            else escalation_days,
        }
        if current:
            if current.date != date:
                vals["state"] = "open"
            current.write(vals)
            return current
        return Deadline.create(dict(vals, kind=kind, employee_id=employee.id, res_model=source._name, res_id=source.id))

    def action_done(self):
        self.write({"state": "done"})
        # Une echeance traitee ne laisse aucune tache ouverte derriere elle.
        self.sudo().activity_ids.action_feedback()

    def action_cancel(self):
        cancelled = self.filtered(lambda d: d.state in OPEN_STATES)
        cancelled.write({"state": "cancelled"})
        cancelled.sudo().activity_ids.unlink()

    # --- Traitement quotidien -------------------------------------------------

    @api.model
    def _cron_process(self, today=None):
        """Une seule marche par passage : un demarrage tardif n'envoie jamais
        alerte, rappel et escalade le meme jour."""
        today = today or fields.Date.today()
        for dl in self.search([("state", "in", ("open", "alerted", "reminded"))]):
            # Une echeance en erreur ne bloque pas toutes les autres, chaque jour.
            try:
                with self.env.cr.savepoint():
                    dl._his_step(today)
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("HR deadline %s: step failed", dl.id)

    def _his_step(self, today):
        if self.state == "open" and self.date - timedelta(days=self.alert_days) <= today:
            self._his_on_alert()
            self.state = "alerted"
        elif self.state == "alerted" and self.date - timedelta(days=self.reminder_days) <= today:
            self._his_on_reminder()
            self.state = "reminded"
        elif self.state == "reminded" and self.date - timedelta(days=self.escalation_days) <= today:
            self._his_on_escalation()
            self.state = "escalated"

    def _his_schedule(self, user, summary):
        self.activity_schedule(
            "mail.mail_activity_data_todo", date_deadline=self.date, summary=summary, user_id=user.id
        )

    def _his_company(self):
        return self.employee_id.company_id or self.env.company

    def _his_on_alert(self):
        self._his_schedule(self.owner_id or self._his_company()._his_hr_user("admin"), self.name)

    def _his_on_reminder(self):
        user = self.owner_id or self._his_company()._his_hr_user("admin")
        self._his_schedule(user, user._his_lang_env()._("Reminder: %s", self.name))

    def _his_on_escalation(self):
        user = self._his_company()._his_hr_user("head")
        self._his_schedule(user, user._his_lang_env()._("Escalation: %s", self.name))
