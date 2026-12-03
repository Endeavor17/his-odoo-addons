from datetime import timedelta

from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.titles import his_title
from odoo.exceptions import UserError
from odoo.tools import format_date


class HisHrCnasReduction(models.Model):
    """Abattement de la cotisation patronale (W2-04 Δ1-3) : dossier ouvert a la
    signature, depot dans le delai, suivi jusqu'a la decision, fin d'abattement
    dans l'echeancier."""

    _name = "his.hr.cnas.reduction"
    _description = "CNAS Contribution Reduction"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "start_date desc, id desc"

    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="cascade")
    start_date = fields.Date(required=True, default=fields.Date.context_today)
    filing_due = fields.Date(compute="_compute_filing_due", store=True)
    state = fields.Selection(
        [("to_file", "To File"), ("filed", "Filed"), ("granted", "Granted"), ("refused", "Refused")],
        default="to_file",
        required=True,
        tracking=True,
    )
    filed_on = fields.Date(readonly=True)
    decision_on = fields.Date()
    decision_file = fields.Binary(string="CNAS Decision", attachment=True)
    reduction_end = fields.Date(string="Reduction Ends On")
    last_reminder_on = fields.Date(readonly=True)

    @api.depends("employee_id", "start_date")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = his_title(rec, self.env._("CNAS Reduction"), rec.employee_id, rec.start_date)

    @api.depends("start_date")
    def _compute_filing_due(self):
        days = int(self.env["ir.config_parameter"].sudo().get_param("his_hr.cnas_filing_days", 10) or 10)
        for cnas in self:
            cnas.filing_due = cnas.start_date and cnas.start_date + timedelta(days=days)

    @api.model
    def _his_open_for(self, employee, start_date):
        existing = self.sudo().search([("employee_id", "=", employee.id), ("state", "!=", "refused")], limit=1)
        if existing:
            return existing.with_env(self.env)
        cnas = self.sudo().create({"employee_id": employee.id, "start_date": start_date})
        window = (cnas.filing_due - cnas.start_date).days
        self.env["his.hr.deadline"]._his_sync(
            cnas, "cnas_filing", cnas.filing_due, employee, alert_days=window, reminder_days=3, escalation_days=1
        )
        return cnas.with_env(self.env)

    def _his_deadline(self, kind):
        return (
            self.env["his.hr.deadline"]
            .sudo()
            .search([("res_model", "=", self._name), ("res_id", "=", self.id), ("kind", "=", kind)], limit=1)
        )

    def action_filed(self):
        for cnas in self.filtered(lambda c: c.state == "to_file"):
            cnas.write({"state": "filed", "filed_on": fields.Date.today()})
            cnas._his_deadline("cnas_filing").action_done()

    def _his_tell_payroll(self, render):
        """render(env) -> resume, rendu dans la langue de la paie."""
        user = (self.employee_id.company_id or self.env.company)._his_hr_user("payroll")
        self.activity_schedule("mail.mail_activity_data_todo", summary=render(user._his_lang_env()), user_id=user.id)

    def action_granted(self):
        for cnas in self:
            if not cnas.decision_file or not cnas.reduction_end:
                raise UserError(_("Attach the CNAS decision and set the end of the reduction."))
            cnas.write({"state": "granted", "decision_on": cnas.decision_on or fields.Date.today()})
            cnas._his_tell_payroll(
                lambda env, c=cnas: env._(
                    "CNAS reduction granted until %s: update PC Paie", format_date(env, c.reduction_end)
                )
            )
            self.env["his.hr.deadline"]._his_sync(cnas, "cnas_end", cnas.reduction_end, cnas.employee_id)

    def action_refused(self):
        for cnas in self:
            if not cnas.decision_file:
                raise UserError(_("Attach the CNAS decision."))
            cnas.write({"state": "refused", "decision_on": cnas.decision_on or fields.Date.today()})
            cnas._his_tell_payroll(lambda env: env._("CNAS reduction refused"))

    @api.model
    def _cron_remind_pending(self, today=None):
        """Tant que la decision n'est pas recue, une relance par periode."""
        today = today or fields.Date.today()
        days = int(self.env["ir.config_parameter"].sudo().get_param("his_hr.cnas_reminder_days", 15) or 15)
        for cnas in self.search([("state", "=", "filed")]):
            user = (cnas.employee_id.company_id or self.env.company)._his_hr_user("admin")
            if cnas.last_reminder_on and cnas.last_reminder_on + timedelta(days=days) > today:
                continue
            cnas.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=user._his_lang_env()._("CNAS decision still awaited"),
                user_id=user.id,
            )
            cnas.last_reminder_on = today
