import logging
import secrets
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from markupsafe import Markup
from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

HIS_STATES = [
    ("review", "CV Review"),
    ("kept", "Shortlisted"),
    ("interview", "Interview Booked"),
    ("evaluation", "Evaluation"),
    ("salary", "Salary Proposal"),
    ("validation", "Awaiting HR Manager"),
    ("exception", "Awaiting Director"),
    ("validated", "Validated"),
    ("mobility", "Internal Mobility"),
    ("offer", "Offer Sent"),
    ("accepted", "Accepted"),
    ("declined", "Declined"),
    ("refused", "Refused"),
]
# Etats ou une candidature est encore « dans la course » pour son poste.
RUNNING = ("kept", "interview", "evaluation", "salary", "validation", "exception", "validated", "offer")


class HrApplicant(models.Model):
    """Candidature du personnel (p.1). Le deroule suit his_state et jamais
    stage_id : une etape sans poste apparaitrait dans la barre de Campus+
    (le coeur ajoute les etapes non rattachees a chaque poste)."""

    _inherit = "hr.applicant"

    his_is_staff = fields.Boolean(related="job_id.his_staff", store=True, string="Staff Recruitment")
    his_state = fields.Selection(
        HIS_STATES, string="Staff Step", tracking=True, copy=False, index=True, group_expand="_his_expand_states"
    )
    his_review_since = fields.Date(string="CV Received On", readonly=True, copy=False)
    his_review_reminded = fields.Boolean(readonly=True, copy=False)
    his_review_escalated = fields.Boolean(readonly=True, copy=False)
    his_employee_id = fields.Many2one("hr.employee", string="Internal Candidate", copy=False, groups="hr.group_hr_user")
    his_internal = fields.Boolean(string="Internal", readonly=True, copy=False)
    his_seniority_months = fields.Integer(string="Seniority (months)", compute="_compute_his_seniority")
    his_seniority_ok = fields.Boolean(string="Seniority Reached", compute="_compute_his_seniority")
    his_pool_consent = fields.Boolean(
        string="Talent Pool Consent", copy=False, help="The candidate agreed to keep the CV in the talent pool."
    )
    his_source = fields.Char(string="Application Source", copy=False)
    his_birthdate = fields.Date(string="Date of Birth", copy=False, groups="hr.group_hr_user")
    his_address = fields.Text(string="Address", copy=False, groups="hr.group_hr_user")
    his_token = fields.Char(readonly=True, copy=False, index=True, groups="base.group_system")
    his_token_expires_on = fields.Date(string="Link Valid Until", readonly=True, copy=False)
    his_candidate_url = fields.Char(compute="_compute_his_candidate_url", groups="base.group_system")

    his_talent_input_id = fields.Many2one("survey.user_input", string="Recruiter Evaluation", readonly=True, copy=False)
    his_manager_input_id = fields.Many2one(
        "survey.user_input", string="Requester Evaluation", readonly=True, copy=False
    )
    his_talent_verdict = fields.Selection(
        [("approve", "Approve"), ("refuse", "Refuse")], string="Recruiter Opinion", readonly=True, copy=False
    )
    his_manager_verdict = fields.Selection(
        [("approve", "Approve"), ("refuse", "Refuse")], string="Requester Opinion", readonly=True, copy=False
    )
    his_eval_reminded_on = fields.Date(readonly=True, copy=False)
    his_late_evaluator_emails = fields.Char(compute="_compute_his_late_evaluator_emails")

    _his_token_uniq = models.Constraint("unique(his_token)", "This link already exists.")

    @api.model
    def _his_expand_states(self, states, domain):
        return [key for key, _label in HIS_STATES]

    def _compute_his_seniority(self):
        need = self._his_param("internal_seniority_months", 12)
        today = fields.Date.today()
        for app in self:
            starts = app.sudo().his_employee_id.version_ids.mapped("contract_date_start")
            first = min(filter(None, starts), default=False)
            months = 0
            if first:
                delta = relativedelta(today, first)
                months = delta.years * 12 + delta.months
            app.his_seniority_months = months
            app.his_seniority_ok = bool(first) and months >= need

    def _compute_his_candidate_url(self):
        base = self.env["ir.config_parameter"].sudo().get_param("web.base.url")
        for app in self:
            token = app.sudo().his_token
            app.his_candidate_url = "%s/his/hr/candidate/%s" % (base, token) if token else False

    # --- Outils ---------------------------------------------------------------------

    def _his_param(self, key, default):
        return int(self.env["ir.config_parameter"].sudo().get_param("his_hr.%s" % key, default) or default)

    def _his_company(self):
        return self.company_id or self.env.company

    def _his_requester(self):
        self.ensure_one()
        return self.job_id.sudo().his_requester_id.filtered("active") or self._his_company()._his_hr_user("head")

    def _his_recruiter(self):
        self.ensure_one()
        return self.job_id.sudo().user_id.filtered("active") or self._his_company()._his_hr_user("talent")

    def _his_task(self, user, render, date_deadline=None, note=None):
        """Une tache par resume, rendu dans la langue de la personne assignee :
        la meme fonction le recalcule pour fermer la tache."""
        self.ensure_one()
        app = self.sudo()
        summary = render(user._his_lang_env())
        if app.activity_ids.filtered(lambda a: a.summary == summary and a.user_id == user):
            return
        app.activity_schedule(
            "mail.mail_activity_data_todo", summary=summary, user_id=user.id, date_deadline=date_deadline, note=note
        )

    def _his_close(self, render):
        for app in self.sudo():
            app.activity_ids.filtered(lambda a: a.summary == render(a.user_id._his_lang_env())).action_feedback()

    def _his_render_review(self):
        name = self.partner_name
        return lambda env: env._("Keep or reject the CV of %s", name)

    def _his_send(self, template_xmlid):
        template = self.env.ref(template_xmlid).sudo()
        for app in self.sudo():
            template.send_mail(app.id)

    def _his_send_link(self, template_xmlid):
        """Nouveau lien personnel (reservation, offre, vivier), puis le courriel."""
        days = self._his_param("ack_expiry_days", 30)
        for app in self.sudo():
            app.write(
                {
                    "his_token": secrets.token_urlsafe(32),
                    "his_token_expires_on": fields.Date.today() + timedelta(days=days),
                }
            )
            app._his_send(template_xmlid)

    def _his_link_valid(self):
        self.ensure_one()
        return bool(self.his_token_expires_on and self.his_token_expires_on >= fields.Date.today())

    def _his_check_requester_or_talent(self):
        """La demandeuse du poste, le Recrutement ou la Responsable RH."""
        if self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent"):
            return
        for app in self:
            if app.sudo().job_id.his_requester_id != self.env.user:
                raise AccessError(_("Only the requester of the job or Talent Acquisition decides on this CV."))

    # --- Evaluation partagee (p.1 Δ8-9) -------------------------------------------------

    def _his_evaluators(self):
        self.ensure_one()
        return self._his_recruiter() | self._his_requester()

    def _his_slot(self):
        return (
            self.env["his.hr.interview.slot"]
            .sudo()
            .search([("applicant_id", "=", self.id), ("state", "in", ("booked", "done"))], order="start desc", limit=1)
        )

    def _his_render_evaluate(self):
        name = self.partner_name
        return lambda env: env._("Evaluate the interview of %s", name)

    def _his_open_evaluations(self):
        """Une grille par evaluateur (le recruteur, la demandeuse), remplies en
        parallele ; la grille du poste si elle existe, sinon la grille livree."""
        for app in self.sudo():
            survey = app.job_id.survey_id or self.env.ref("his_hr_recruitment.survey_staff_interview")
            answers = {}
            for role, user in (("talent", app._his_recruiter()), ("manager", app._his_requester())):
                if user not in answers:
                    answer = survey.sudo()._create_answer(user=user, check_attempts=False)
                    answer.applicant_id = app
                    answers[user] = answer
                app["his_%s_input_id" % role] = answers[user]
            slot = app._his_slot()
            for user, answer in answers.items():
                link = answer.get_base_url() + answer.get_start_url()
                env = user._his_lang_env()
                app._his_task(
                    user,
                    app._his_render_evaluate(),
                    slot.start.date() if slot else None,
                    note=Markup("<a href='%s'>%s</a>") % (link, env._("Open the evaluation grid")),
                )
            app.write({"his_talent_verdict": False, "his_manager_verdict": False})

    def action_his_verdict(self, verdict):
        """Avis du recruteur ou de la demandeuse, apres sa propre grille."""
        for app in self:
            sudo = app.sudo()
            roles = [
                role
                for role, user in (("talent", sudo._his_recruiter()), ("manager", sudo._his_requester()))
                if user == self.env.user
            ]
            if not roles:
                raise AccessError(_("Only the recruiter or the requester of the job gives an opinion."))
            if sudo.his_state not in ("interview", "evaluation"):
                raise UserError(_("The interview is not waiting for an opinion."))
            if sudo["his_%s_input_id" % roles[0]].state != "done":
                raise UserError(_("Fill in your evaluation grid first."))
            sudo.write({"his_%s_verdict" % role: verdict for role in roles})
            sudo._his_close(sudo._his_render_evaluate())
            if verdict == "refuse":
                sudo._his_refuse(self.env.ref("his_hr_recruitment.refuse_reason_not_fit"))
            elif sudo.his_talent_verdict == "approve" and sudo.his_manager_verdict == "approve":
                sudo.his_state = "salary"
                name = sudo.partner_name
                sudo._his_task(
                    sudo._his_requester(),
                    lambda env, name=name: env._("Enter the schedule and working days of %s", name),
                )

    def action_his_approve(self):
        return self.action_his_verdict("approve")

    def action_his_disapprove(self):
        return self.action_his_verdict("refuse")

    def _compute_his_late_evaluator_emails(self):
        for app in self:
            sudo = app.sudo()
            late = [
                user.email
                for role, user in (("talent", sudo._his_recruiter()), ("manager", sudo._his_requester()))
                if sudo["his_%s_input_id" % role] and sudo["his_%s_input_id" % role].state != "done"
            ]
            app.his_late_evaluator_emails = ",".join(sorted(set(filter(None, late))))

    @api.model
    def _cron_evaluation_reminders(self, today=None):
        """Des le lendemain de l'entretien, un rappel par jour a qui n'a pas
        rempli sa grille."""
        today = today or fields.Date.today()
        template = self.env.ref("his_hr_recruitment.mail_template_evaluation_reminder").sudo()
        for app in self.sudo().search([("his_state", "in", ("interview", "evaluation"))]):
            try:
                with self.env.cr.savepoint():
                    slot = app._his_slot()
                    if not slot or slot.stop.date() >= today:
                        continue
                    app.his_state = "evaluation"
                    if slot.state == "booked":
                        slot.state = "done"
                    if app.his_eval_reminded_on != today and app.his_late_evaluator_emails:
                        template.send_mail(app.id)
                        app.his_eval_reminded_on = today
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Applicant %s: evaluation reminder failed", app.id)

    # --- Protection de l'identite (regle 8) -------------------------------------------

    def _inverse_partner_email(self):
        """Le coeur retrouve un contact par email puis le renomme avec le nom
        tape : une candidature du personnel garde ses propres coordonnees, le
        referentiel n'est touche qu'a la validation (his.hr.hiring._his_match_person)."""
        staff = self.filtered(lambda a: a.job_id.sudo().his_staff)
        return super(HrApplicant, self - staff)._inverse_partner_email()

    # --- Arrivee d'une candidature ----------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        applicants = super().create(vals_list)
        for app in applicants.filtered("his_is_staff"):
            app.sudo()._his_start()
        return applicants

    def _his_find_employee(self):
        email = tools.email_normalize(self.email_from or "")
        if not email:
            return self.env["hr.employee"]
        return (
            self.env["hr.employee"]
            .sudo()
            .search(["|", ("work_email", "=ilike", email), ("private_email", "=ilike", email)], limit=1)
        )

    def _his_start(self):
        employee = self._his_find_employee()
        self.write(
            {
                "his_state": "review",
                "his_review_since": fields.Date.today(),
                "his_employee_id": employee.id,
                "his_internal": bool(employee),
            }
        )
        self._his_send("his_hr_recruitment.mail_template_applicant_received")
        self._his_task(
            self._his_requester(),
            self._his_render_review(),
            fields.Date.today() + timedelta(days=self._his_param("cv_review_days", 2)),
        )

    # --- Tri des CV par la demandeuse (p.1 Δ5-6) -------------------------------------

    def action_his_keep(self):
        self._his_check_requester_or_talent()
        for app in self.sudo():
            if app.his_state != "review":
                raise UserError(_("This CV has already been reviewed."))
            app.his_state = "kept"
            app._his_close(app._his_render_review())
            app._his_send_link("his_hr_recruitment.mail_template_applicant_book")

    def action_his_reject(self, reason_id):
        self._his_check_requester_or_talent()
        reason = self.env["hr.applicant.refuse.reason"].sudo().browse(reason_id).exists()
        if not reason:
            raise UserError(_("Choose the reason of the refusal."))
        for app in self.sudo():
            if app.his_state != "review":
                raise UserError(_("This CV has already been reviewed."))
            app._his_close(app._his_render_review())
            app._his_refuse(reason)

    def action_his_open_reject(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Refuse the Candidate"),
            "res_model": "his.hr.applicant.refuse.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_applicant_id": self.id},
        }

    def _his_refuse(self, reason):
        """Refus notifie, avec la demande de consentement au vivier (loi 18-07)
        tant qu'il n'est pas donne ; puis la boucle vers le candidat suivant."""
        for app in self.sudo():
            app.write(
                {
                    "his_state": "refused",
                    "refuse_reason_id": reason.id,
                    "refuse_date": fields.Datetime.now(),
                    "active": False,
                }
            )
            if app.his_pool_consent:
                app._his_send("his_hr_recruitment.mail_template_applicant_refused")
            else:
                app._his_send_link("his_hr_recruitment.mail_template_applicant_refused")
            app._his_next_candidate_check()

    def _his_next_candidate_check(self):
        for app in self.sudo():
            running = self.search_count(
                [("job_id", "=", app.job_id.id), ("his_state", "in", RUNNING), ("id", "!=", app.id)]
            )
            if not running:
                job = app.job_id.name
                app._his_task(
                    app._his_recruiter(),
                    lambda env, job=job: env._("No candidate left for %s: pick the next one or republish", job),
                )

    @api.model
    def _cron_cv_review(self, today=None):
        """Relance la demandeuse a J+2, previent la Responsable RH a J+4 (p.1 Δ5)."""
        today = today or fields.Date.today()
        remind = self._his_param("cv_review_days", 2)
        escalate = self._his_param("cv_escalation_days", 4)
        for app in self.sudo().search([("his_state", "=", "review"), ("his_review_since", "!=", False)]):
            try:
                with self.env.cr.savepoint():
                    if not app.his_review_reminded and app.his_review_since + timedelta(days=remind) <= today:
                        app._his_send("his_hr_recruitment.mail_template_cv_review_reminder")
                        app.his_review_reminded = True
                    if not app.his_review_escalated and app.his_review_since + timedelta(days=escalate) <= today:
                        name = app.partner_name
                        app._his_task(
                            app._his_company()._his_hr_user("head"),
                            lambda env, name=name: env._("CV of %s still not reviewed by the requester", name),
                        )
                        app.his_review_escalated = True
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Applicant %s: CV review step failed", app.id)
