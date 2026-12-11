import logging
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang_id
from odoo.addons.his_hr_training.models.common import param
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class HisHrQvpCampaign(models.Model):
    """La campagne QVP d'un mois (W2-10 Δ1, Rec. 39) : invitations directes au
    salarie, relance, cloture, puis resultats d'equipe et signaux de retention."""

    _name = "his.hr.qvp.campaign"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "QVP Campaign"
    _order = "month desc"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    month = fields.Date(required=True, readonly=True, help="First day of the month.")
    close_date = fields.Date(readonly=True)
    opened_on = fields.Date(readonly=True)
    state = fields.Selection([("open", "Open"), ("closed", "Closed")], default="open", required=True, readonly=True)
    reminded = fields.Boolean(readonly=True)
    answer_ids = fields.One2many("his.hr.qvp.answer", "campaign_id", groups="his_hr_dossier.group_hr_talent")
    invited_count = fields.Integer(compute="_compute_counts", compute_sudo=True)
    answered_count = fields.Integer(compute="_compute_counts", compute_sudo=True)

    _company_month_uniq = models.Constraint("unique(company_id, month)", "One QVP campaign per month.")

    @api.depends("month")
    def _compute_display_name(self):
        for campaign in self:
            campaign.display_name = _("QVP %s", campaign.month.strftime("%Y-%m")) if campaign.month else ""

    def _compute_counts(self):
        for campaign in self:
            answers = self.env["his.hr.qvp.answer"].sudo().search([("campaign_id", "=", campaign.id)])
            campaign.invited_count = len(answers)
            campaign.answered_count = len(answers.filtered(lambda a: a.state == "done"))

    def write(self, vals):
        if not self.env.su and set(vals) - {"message_main_attachment_id"}:
            raise UserError(_("A QVP campaign is run by the scheduled job."))
        return super().write(vals)

    @api.model
    def _his_colour(self, score):
        if score >= param(self.env, "qvp_green", 70):
            return "green"
        if score < param(self.env, "qvp_red", 50):
            return "red"
        return "yellow"

    # --- Ouverture ----------------------------------------------------------------

    @api.model
    def _his_invitees(self, company, month):
        """Salaries actifs avec un compte, sauf leur premier mois (les suivis 1/3/6 mois les couvrent)
        et les vacataires (enseignants a l'heure, hors processus du personnel)."""
        employees = (
            self.env["hr.employee"]
            .sudo()
            .search([("company_id", "=", company.id), ("user_id", "!=", False), ("his_is_vacataire", "=", False)])
        )
        newcomer_after = month - relativedelta(months=1)
        return employees.filtered(
            lambda e: (
                e.user_id.active
                and not e.user_id.share
                and not ((first := e._get_first_contract_date()) and first > newcomer_after)
            )
        )

    def _his_open(self, employees=None):
        """Une invitation par salarie, avec son lien, et une tache « notez votre equipe » par responsable."""
        survey = self.env.ref("his_hr_qvp.survey_qvp").sudo()
        Answer = self.env["his.hr.qvp.answer"].sudo()
        Rating = self.env["his.hr.qvp.rating"].sudo()
        for campaign in self.sudo():
            invitees = employees if employees is not None else self._his_invitees(campaign.company_id, campaign.month)
            label = campaign.month.strftime("%Y-%m")
            managers = self.env["res.users"]
            for emp in invitees:
                user = emp.user_id
                # Sans langue, le lien s'ouvrait dans la premiere langue du site (arabe).
                inp = survey._create_answer(user=user, check_attempts=False, lang_id=his_lang_id(self.env, user.lang))
                Answer.create(
                    {
                        "campaign_id": campaign.id,
                        "employee_id": emp.id,
                        "department_id": emp.department_id.id,
                        "user_input_id": inp.id,
                    }
                )
                lang = user._his_lang_env()
                campaign._his_notify_survey(
                    user,
                    inp,
                    lang._("Quality of work life: %s", label),
                    lang._("Three minutes, confidential: only Talent Acquisition and the HR manager read it."),
                )
                manager = emp.parent_id.user_id
                if manager and manager.active and manager != user:
                    Rating.create({"campaign_id": campaign.id, "employee_id": emp.id, "manager_id": manager.id})
                    managers |= manager
            for manager in managers:
                campaign.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=manager._his_lang_env()._("Rate your team for %s", label),
                    user_id=manager.id,
                    date_deadline=campaign.close_date,
                )

    def _his_notify_survey(self, user, user_input, subject, text):
        """Le bouton du courriel ouvre le questionnaire de la personne, pas la
        campagne (ecran reserve a Talent)."""
        lang = user._his_lang_env()
        url = user_input.get_base_url() + user_input.get_start_url()
        title = lang._("Answer the questionnaire")
        # Le lien reste aussi dans le texte : la boite de reception d'Odoo n'affiche pas le bouton.
        self.with_context(his_qvp_button={"url": url, "title": title}).message_notify(
            partner_ids=user.partner_id.ids,
            subject=subject,
            body=Markup("<p>%s</p><p><a href='%s'>%s</a></p>") % (text, url, title),
        )

    def _notify_get_recipients_groups(self, message, model_description, msg_vals=False):
        groups = super()._notify_get_recipients_groups(message, model_description, msg_vals=msg_vals)
        button = self.env.context.get("his_qvp_button")
        if button:
            for _name, _filter, data in groups:
                data["has_button_access"] = True
                data["button_access"] = dict(button)
        return groups

    def _his_remind(self):
        for campaign in self.sudo():
            for answer in campaign.answer_ids.filtered(lambda a: a.state == "invited"):
                user = answer.employee_id.user_id
                lang = user._his_lang_env()
                campaign._his_notify_survey(
                    user,
                    answer.user_input_id,
                    lang._("Reminder: quality of work life"),
                    lang._("Your answer counts until the end of the month."),
                )
            campaign.reminded = True

    # --- Cloture -------------------------------------------------------------------

    def _his_close(self):
        """Fige les notes des responsables, prend la photo par equipe et compte les signaux."""
        for campaign in self.sudo().filtered(lambda c: c.state == "open"):
            campaign.state = "closed"
            campaign.activity_ids.action_feedback()
            self.env["his.hr.qvp.team.result"]._his_snapshot(campaign)
            if campaign.company_id.his_hr_retention_enabled:
                self.env["his.hr.retention.case"]._his_signals(campaign)

    # --- Tache planifiee ----------------------------------------------------------

    @api.model
    def _cron_his_qvp(self, today=None):
        today = today or fields.Date.context_today(self)
        steps = []
        month = today.replace(day=1)
        for company in self.env["res.company"].sudo().search([("his_hr_qvp_enabled", "=", True)]):
            if today.day >= param(self.env, "qvp_send_day", 1) and not self.sudo().search_count(
                [("company_id", "=", company.id), ("month", "=", month)]
            ):
                steps.append((company, lambda c=company: self._his_create(c, month, today)._his_open()))
        reminder = param(self.env, "qvp_reminder_days", 7)
        for campaign in self.sudo().search([("state", "=", "open"), ("reminded", "=", False)]):
            # Pas de relance pour un mois deja termine (relecture M6).
            if campaign.opened_on + timedelta(days=reminder) <= today and campaign.close_date >= today:
                steps.append((campaign, campaign._his_remind))
        # Le dernier jour compte en entier : la campagne se clot le lendemain.
        for campaign in self.sudo().search([("state", "=", "open"), ("close_date", "<", today)]):
            steps.append((campaign, campaign._his_close))
        steps.append((self, lambda: self.env["his.hr.turnover.report"]._his_cron_generate(today)))
        for record, step in steps:
            try:
                with self.env.cr.savepoint():
                    step()
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("QVP: scheduled step failed on %s", record)

    @api.model
    def _his_create(self, company, month, today):
        return self.sudo().create(
            {
                "company_id": company.id,
                "month": month,
                "close_date": month + relativedelta(months=1, days=-1),
                "opened_on": today,
            }
        )

    def action_his_rate_team(self):
        return self.env["ir.actions.act_window"]._for_xml_id("his_hr_qvp.action_his_qvp_rating")
