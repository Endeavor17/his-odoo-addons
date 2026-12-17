import base64
import logging
import secrets
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from markupsafe import Markup
from odoo import _, api, fields, models, tools
from odoo.addons.his_hr_dossier.models.lang import his_detached_mail, his_lang, his_lang_id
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
# Champs du deroule : ecrits par les boutons (sudo) seulement, jamais a la main
# ni par RPC (relecture finale C1 : la liste deroulante sautait les controles).
PROTECTED = {
    "his_state",
    "his_review_since",
    "his_talent_input_id",
    "his_manager_input_id",
    "his_talent_verdict",
    "his_manager_verdict",
    "his_salary_decided_by_id",
    "his_staff_person_id",
    "his_staff_suggested_person_id",
    "his_offer_sent_on",
    "his_offer_pdf",
    "his_hiring_id",
    "his_hiring_error",
    "his_token",
    "his_token_expires_on",
    "his_pool_answered",
    "his_retention_listed",
    "his_internal",
}
# Conditions de l'offre : modifiables a l'etape du salaire seulement.
TERMS = {
    "his_salary",
    "his_contract_type_id",
    "his_start_date",
    "his_contract_end_date",
    "his_trial_end_date",
    "his_calendar_id",
}
# Qui est candidat, et a quoi : fixe des que le salaire est soumis, ce que la RH valide est ce qui est offert.
FROZEN = {"job_id", "partner_name", "email_from", "partner_phone", "partner_id", "his_employee_id"}
FROZEN_STATES = ("validation", "exception", "validated", "mobility", "offer", "accepted")
# Etats ou une candidature est encore « dans la course » pour son poste.
RUNNING = ("kept", "interview", "evaluation", "salary", "validation", "exception", "validated", "offer")


class HrApplicant(models.Model):
    """Candidature du personnel (p.1). Le deroule suit his_state et jamais
    stage_id : une etape sans poste apparaitrait dans la barre de Campus+
    (le coeur ajoute les etapes non rattachees a chaque poste)."""

    _inherit = "hr.applicant"

    his_is_staff = fields.Boolean(related="job_id.his_staff", store=True, string="Staff Recruitment")
    his_state = fields.Selection(
        HIS_STATES,
        string="Staff Step",
        tracking=True,
        copy=False,
        index=True,
        readonly=True,
        group_expand="_his_expand_states",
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

    # --- Salaire, conditions, offre (p.1 Δ10-12, p.2 Δ1-3) ---
    his_currency_id = fields.Many2one(related="company_id.currency_id", string="Currency")
    his_salary = fields.Monetary(
        string="Proposed Salary",
        currency_field="his_currency_id",
        copy=False,
        tracking=True,
        groups="his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_admin,his_hr_dossier.group_hr_payroll,his_hr_dossier.group_hr_director",
    )
    his_salary_in_grid = fields.Boolean(
        string="Within the Grid",
        compute="_compute_his_salary_in_grid",
        groups="his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_admin,his_hr_dossier.group_hr_payroll,his_hr_dossier.group_hr_director",
    )
    his_contract_type_id = fields.Many2one("hr.contract.type", string="Contract Type", copy=False)
    his_start_date = fields.Date(string="Start Date", copy=False)
    his_contract_end_date = fields.Date(string="Contract End Date", copy=False)
    his_trial_end_date = fields.Date(string="End of Probation", copy=False)
    his_calendar_id = fields.Many2one(
        "resource.calendar", string="Schedule and Working Days", copy=False, help="Entered by the requester."
    )
    his_salary_decided_by_id = fields.Many2one("res.users", string="Salary Validated By", readonly=True, copy=False)
    his_staff_person_id = fields.Many2one(
        "his.person", string="Person Record", readonly=True, copy=False, groups="hr.group_hr_user"
    )
    his_staff_suggested_person_id = fields.Many2one(
        "his.person", string="Looks Like", readonly=True, copy=False, groups="hr.group_hr_user"
    )
    his_confirmed_new = fields.Boolean(
        string="Confirmed New Person",
        copy=False,
        groups="hr.group_hr_user",
        help="Tick when the suggested person is a namesake.",
    )
    his_offer_pdf = fields.Binary(
        string="Offer Letter",
        attachment=True,
        readonly=True,
        copy=False,
        groups="his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_admin,his_hr_dossier.group_hr_payroll,his_hr_dossier.group_hr_director",
    )
    his_offer_pdf_name = fields.Char(copy=False)
    his_offer_sent_on = fields.Date(readonly=True, copy=False)
    his_offer_reminded = fields.Boolean(readonly=True, copy=False)
    his_offer_expired_listed = fields.Boolean(readonly=True, copy=False)
    his_hiring_id = fields.Many2one("his.hr.hiring", string="Hiring", readonly=True, copy=False)
    his_hiring_error = fields.Text(readonly=True, copy=False)
    his_pool_answered = fields.Boolean(readonly=True, copy=False)
    his_retention_listed = fields.Boolean(readonly=True, copy=False)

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

    def _his_reply_user(self):
        """Qui recoit la reponse d'un candidat a un courriel sans fiche (lien personnel, offre)."""
        return self._his_recruiter()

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

    def _his_send(self, template_xmlid, detach=False):
        """`detach` : le courriel porte un lien personnel, il ne passe pas par l'historique de la
        candidature, que lisent la demandeuse du poste et les recruteurs."""
        template = self.env.ref(template_xmlid).sudo()
        for app in self.sudo():
            template.with_context(lang=his_lang(self.env)).send_mail(
                app.id, email_values=his_detached_mail(app._his_reply_user()) if detach else None
            )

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
            app._his_send(template_xmlid, detach=True)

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

    # --- Entretien reserve (crochets : la piste academique a les siens) ------------------

    def _his_interview_partners(self, slot):
        """Les invites du rendez-vous."""
        return slot.interviewer_ids.partner_id

    def _his_on_booked(self, slot):
        """Apres la reservation (creneau verrouille, rendez-vous cree) : etape, courriel, grilles."""
        self.ensure_one()
        self.his_state = "interview"
        self._his_send_interview_confirmation(slot)
        self._his_open_evaluations()

    def _his_send_interview_confirmation(self, slot):
        self.env.ref("his_hr_recruitment.mail_template_interview_confirmed").sudo().with_context(
            lang=his_lang(self.env, self.partner_id.lang)
        ).send_mail(slot.id)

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
                    answer = survey.sudo()._create_answer(
                        user=user, check_attempts=False, lang_id=his_lang_id(self.env, user.lang)
                    )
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
                        template.with_context(lang=his_lang(self.env)).send_mail(app.id)
                        app.his_eval_reminded_on = today
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Applicant %s: evaluation reminder failed", app.id)

    @api.model
    def get_view(self, view_id=None, view_type="form", **options):
        """Le coeur remplace tout formulaire par son formulaire d'interviewer pour
        qui n'est qu'interviewer (responsable d'equipe, directeur) ; ce formulaire
        porte les sous-vues de Campus+ qu'ils ne peuvent pas lire. Le formulaire
        du personnel, demande explicitement, est garde tel quel."""
        staff = self.env.ref("his_hr_recruitment.hr_applicant_view_form_his_staff_only", raise_if_not_found=False)
        if view_type == "form" and staff and view_id == staff.id:
            # On saute la seule surcharge de hr_recruitment, les autres restent.
            core = next(
                cls
                for cls in type(self).__mro__
                if cls.__module__ == "odoo.addons.hr_recruitment.models.hr_applicant" and "get_view" in vars(cls)
            )
            return super(core, self).get_view(view_id, view_type, **options)
        return super().get_view(view_id, view_type, **options)

    def action_his_open_staff_form(self):
        """Depuis le formulaire natif (lien generique) vers celui du personnel."""
        self.ensure_one()
        return self.get_formview_action()

    def get_formview_id(self, access_uid=None):
        """Activites, liens et mentions ouvrent le formulaire du personnel :
        le formulaire natif porte les sous-vues de Campus+ (voir la vue)."""
        if len(self) == 1 and self.sudo().his_is_staff:
            return self.env.ref("his_hr_recruitment.hr_applicant_view_form_his_staff_only").id
        return super().get_formview_id(access_uid=access_uid)

    def write(self, vals):
        if not self.env.su:
            if set(vals) & PROTECTED:
                raise AccessError(_("This step changes through its buttons only."))
            if set(vals) & TERMS and self.filtered(lambda a: a.his_is_staff and a.his_state != "salary"):
                raise AccessError(_("The terms of the offer change at the salary step only."))
            frozen = self.filtered(lambda a: a.his_state in FROZEN_STATES)
            if set(vals) == {"partner_id"}:
                # Ecrire au candidat, ou prendre rendez-vous, lui donne un contact : le sien (meme courriel).
                contact = self.env["res.partner"].browse(vals["partner_id"]).sudo()
                frozen = frozen.filtered(
                    lambda a: (
                        a.partner_id
                        or not contact.email_normalized
                        or contact.email_normalized != tools.email_normalize(a.email_from or "")
                    )
                )
            if set(vals) & FROZEN and frozen:
                raise AccessError(_("The candidate and the job are fixed once the salary is submitted."))
        return super().write(vals)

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
        if not self.env.su and any(app[f] for app in applicants.sudo() for f in PROTECTED):
            # Sur le resultat : ni les valeurs, ni un default_* du contexte ne sautent le deroule.
            raise AccessError(_("This step changes through its buttons only."))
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
        """Au tri, la demandeuse ou le Recrutement ; ensuite (desistement,
        candidat ecarte), le Recrutement seul (relecture I3)."""
        reason = self.env["hr.applicant.refuse.reason"].sudo().browse(reason_id).exists()
        if not reason:
            raise UserError(_("Choose the reason of the refusal."))
        talent = self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")
        for app in self:
            state = app.sudo().his_state
            if state == "review":
                app._his_check_requester_or_talent()
            elif state in RUNNING:
                if not talent:
                    raise AccessError(_("After the CV review, only Talent Acquisition refuses a candidate."))
            else:
                raise UserError(_("This application cannot be refused any more."))
            app.sudo()._his_refuse(reason)

    def action_his_resend_link(self):
        """Lien expire : le Recrutement renvoie la reservation ou l'offre."""
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")):
            raise AccessError(_("Only Talent Acquisition sends a link again."))
        for app in self.sudo():
            if app.his_state == "kept":
                app._his_send_link("his_hr_recruitment.mail_template_applicant_book")
            elif app.his_state == "offer":
                app.write({"his_offer_reminded": False, "his_offer_expired_listed": False})
                app._his_send_offer_mail()
            else:
                raise UserError(_("There is no link to send at this step."))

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
        tant qu'il n'est pas donne ; puis la boucle vers le candidat suivant.
        Les taches ouvertes se ferment, un creneau reserve se libere."""
        for app in self.sudo():
            app.activity_ids.action_feedback()
            slot = app._his_slot().filtered(lambda s: s.state == "booked")
            if slot:
                slot.calendar_event_id.active = False
                slot.state = "cancelled"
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

    # --- Salaire et validation (p.1 Δ10-11) ---------------------------------------------

    def _compute_his_salary_in_grid(self):
        Grid = self.env["his.hr.salary.grid"]
        for app in self:
            app.his_salary_in_grid = Grid._his_contains(app.job_id, app.sudo().his_salary)

    def action_his_submit_salary(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")):
            raise AccessError(_("Only Talent Acquisition proposes the salary."))
        cdd = self.env.ref("his_hr_base.contract_type_dz_cdd", raise_if_not_found=False)
        for app in self.sudo():
            if app.his_state != "salary":
                raise UserError(_("The salary is proposed once both evaluations approve the candidate."))
            if not (app.his_salary and app.his_contract_type_id and app.his_start_date and app.his_calendar_id):
                raise UserError(_("Enter the salary, the contract type, the start date and the schedule first."))
            if app.his_contract_type_id == cdd and not app.his_contract_end_date:
                raise UserError(_("A fixed-term contract needs its end date."))
            name = app.partner_name
            app._his_close(lambda env, name=name: env._("Enter the schedule and working days of %s", name))
            if app.his_salary_in_grid:
                app.his_state = "validation"
                user = app._his_company()._his_hr_user("head")
            else:
                app.his_state = "exception"
                user = app._his_company()._his_hr_user("director")
            app._his_task(user, app._his_render_validate())

    def _his_render_validate(self):
        name = self.partner_name
        return lambda env: env._("Validate the candidate and the salary of %s", name)

    def action_his_use_suggested_person(self):
        if not (self.env.su or self.env.user.has_group("hr.group_hr_user")):
            raise AccessError(_("Only HR confirms a person record."))
        for app in self.sudo().filtered("his_staff_suggested_person_id"):
            app.write(
                {"his_staff_person_id": app.his_staff_suggested_person_id.id, "his_staff_suggested_person_id": False}
            )

    def action_his_validate(self):
        """Candidat et salaire valides (la Responsable RH dans la grille, le
        directeur hors grille) : rapprochement du referentiel, puis offre ou
        mobilite interne."""
        for app in self:
            group = {
                "validation": "his_hr_dossier.group_hr_head",
                "exception": "his_hr_dossier.group_hr_director",
            }.get(app.sudo().his_state)
            if not group:
                raise UserError(_("Nothing to validate on this application."))
            if not (self.env.su or self.env.user.has_group(group)):
                raise AccessError(_("This validation belongs to another role."))
            sudo = app.sudo()
            sudo.his_salary_decided_by_id = self.env.uid
            internal = sudo.his_employee_id.filtered("active")
            if internal:
                # Salarie actif : mobilite d'emblee, sans passer par le matcheur
                # (un salarie sans fiche personne serait sinon rapproche d'un autre).
                sudo.his_staff_person_id = internal.person_id
            elif not sudo._his_link_person():
                person = sudo.his_staff_suggested_person_id
                return {
                    "type": "ir.actions.client",
                    "tag": "display_notification",
                    "params": {
                        "type": "warning",
                        "sticky": True,
                        "title": _("Already in the register?"),
                        "message": _(
                            "%(name)s looks like %(person)s (%(matricule)s). Use that person, or tick "
                            "“Confirmed New Person” if it is a namesake, then validate again.",
                            name=sudo.partner_name,
                            person=person.display_name,
                            matricule=person.matricule_affiche or _("no registration number yet"),
                        ),
                        "next": {"type": "ir.actions.client", "tag": "soft_reload"},
                    },
                }
            sudo._his_close(sudo._his_render_validate())
            # Un salarie actif, par la candidature (meme sans fiche personne) ou
            # par la personne : mobilite, jamais une seconde embauche (relecture I4).
            employee = internal or self.env["hr.employee"].sudo().search(
                [("person_id", "=", sudo.his_staff_person_id.id)], limit=1
            )
            if employee:
                sudo.his_state = "mobility"
                admin = sudo._his_company()._his_hr_user("admin")
                # Sur la fiche salarie, que l'Administration RH ouvre (relecture I5).
                employee.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=admin._his_lang_env()._(
                        "Change the job of %(name)s to %(job)s (internal mobility)",
                        name=employee.name,
                        job=sudo.job_id.name,
                    ),
                    user_id=admin.id,
                )
            else:
                sudo.his_state = "validated"
        return True

    def _his_link_person(self):
        """La meme personne, jamais une seconde fiche (regles 9 et 10)."""
        self.ensure_one()
        if self.his_staff_person_id:
            return True
        internal = self.his_employee_id.person_id
        if internal:
            self.his_staff_person_id = internal
            return True
        person, suggested = self.env["his.hr.hiring"]._his_match_person(
            self.partner_name, self.email_from, self.partner_phone, self.his_confirmed_new
        )
        if suggested:
            self.his_staff_suggested_person_id = suggested
            return False
        self.his_staff_person_id = person
        return True

    # --- Offre (p.2 Δ1-3) ------------------------------------------------------------------

    def action_his_send_offer(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")):
            raise AccessError(_("Only Talent Acquisition sends an offer."))
        report = self.env.ref("his_hr_recruitment.report_offer_letter")
        for app in self.sudo():
            if app.his_state != "validated" or not app.his_is_staff:
                raise UserError(_("An offer is sent once the candidate and the salary are validated."))
            lang = his_lang(self.env, app.partner_id.lang)
            pdf, _fmt = self.env["ir.actions.report"].sudo().with_context(lang=lang)._render_qweb_pdf(report, app.ids)
            # Le PDF porte le salaire : champ a groupes (relecture finale I1), jamais
            # une piece jointe de la candidature, que la demandeuse lirait.
            app.write(
                {
                    "his_state": "offer",
                    "his_offer_sent_on": fields.Date.today(),
                    "his_offer_reminded": False,
                    "his_offer_pdf": base64.b64encode(pdf),
                    "his_offer_pdf_name": "Offer - %s.pdf" % app.partner_name,
                }
            )
            app._his_send_offer_mail()

    def _his_send_offer_mail(self):
        """Nouveau lien et le courriel, PDF joint par une piece sans fiche
        (lisible de son seul createur et de l'administrateur)."""
        self.ensure_one()
        days = self._his_param("ack_expiry_days", 30)
        self.write(
            {"his_token": secrets.token_urlsafe(32), "his_token_expires_on": fields.Date.today() + timedelta(days=days)}
        )
        attachment = (
            self.env["ir.attachment"]
            .sudo()
            .create({"name": self.his_offer_pdf_name, "datas": self.his_offer_pdf, "mimetype": "application/pdf"})
        )
        template = self.env.ref("his_hr_recruitment.mail_template_offer").sudo()
        template.with_context(lang=his_lang(self.env)).send_mail(
            self.id, email_values=his_detached_mail(self._his_reply_user(), attachment_ids=[(4, attachment.id)])
        )

    def _his_hiring_vals(self):
        self.ensure_one()
        manager = self._his_requester().employee_ids[:1]
        return {
            "name": self.partner_name,
            "private_email": self.email_from,
            "phone": self.partner_phone,
            "person_id": self.his_staff_person_id.id,
            "applicant_id": self.id,
            "company_id": self._his_company().id,
            "job_id": self.job_id.id,
            "department_id": self.job_id.department_id.id,
            "manager_id": manager.id,
            "contract_type_id": self.his_contract_type_id.id,
            "start_date": self.his_start_date,
            "contract_end_date": self.his_contract_end_date,
            "trial_end_date": self.his_trial_end_date,
            "wage": self.his_salary,
            "resource_calendar_id": self.his_calendar_id.id,
        }

    def _his_answer_offer(self, answer, reason, ip):
        """Reponse du candidat depuis sa page. Jamais d'exception vers la page :
        une embauche qui ne demarre pas est montree a la RH (Review Focus 3)."""
        self.ensure_one()
        app = self.sudo()
        if app.his_state != "offer" or not app._his_link_valid() or answer not in ("accept", "decline"):
            return False
        when = fields.Datetime.now()
        if answer == "decline":
            app.message_post(
                body=_(
                    "Offer declined online on %(when)s from %(ip)s. Reason: %(reason)s",
                    when=when,
                    ip=ip,
                    reason=reason or "-",
                )
            )
            app.write({"refuse_date": when})
            app.write(
                {
                    "his_state": "declined",
                    "refuse_reason_id": self.env.ref("his_hr_recruitment.refuse_reason_declined_offer").id,
                    "active": False,
                }
            )
            app._his_next_candidate_check()
            return True
        app.message_post(body=_("Offer accepted online on %(when)s from %(ip)s.", when=when, ip=ip))
        app.write({"his_state": "accepted", "date_closed": when})
        request = app.job_id.his_request_id
        if request:
            request.hired_count += 1
        try:
            with self.env.cr.savepoint():
                app.his_hiring_id = self.env["his.hr.hiring"]._his_create_from_vals(app._his_hiring_vals())
        except Exception as error:  # pylint: disable=broad-exception-caught
            _logger.exception("Applicant %s: hiring could not start", app.id)
            app.his_hiring_error = str(error)
            admin = app._his_company()._his_hr_user("admin")
            # Sur le poste, que l'Administration RH ouvre (relecture I5).
            app.job_id.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=admin._his_lang_env()._(
                    "Offer accepted by %s but the hiring could not start: start it by hand", app.partner_name
                ),
                note=Markup("<p>%s</p><p>%s</p>") % (app.email_from or "", str(error)),
                user_id=admin.id,
            )
            return True
        name, start = app.partner_name, fields.Date.to_string(app.his_start_date)
        arrival = lambda env, name=name, start=start: env._("%(name)s arrives on %(date)s", name=name, date=start)  # noqa: E731
        for user in app._his_requester() | app._his_company()._his_hr_user("training"):
            app._his_task(user, arrival, app.his_start_date)
        return True

    def _his_answer_pool(self, answer):
        self.ensure_one()
        app = self.sudo()
        if app.his_pool_answered or app.his_state not in ("refused", "declined") or not app._his_link_valid():
            return False
        app.write({"his_pool_consent": answer == "yes", "his_pool_answered": True})
        return True

    @api.model
    def _cron_offers_and_retention(self, today=None):
        """Relance de l'offre a J+3, tache au Recrutement quand le lien expire,
        puis la revue de conservation des CV (W2-06 Δ10) : rien n'est supprime."""
        today = today or fields.Date.today()
        remind = self._his_param("offer_reminder_days", 3)
        template = self.env.ref("his_hr_recruitment.mail_template_offer_reminder").sudo()
        for app in self.sudo().search([("his_state", "=", "offer"), ("his_offer_sent_on", "!=", False)]):
            try:
                with self.env.cr.savepoint():
                    if not app.his_offer_reminded and app.his_offer_sent_on + timedelta(days=remind) <= today:
                        template.with_context(lang=his_lang(self.env)).send_mail(
                            app.id, email_values=his_detached_mail(app._his_reply_user())
                        )
                        app.his_offer_reminded = True
                    if (
                        not app.his_offer_expired_listed
                        and app.his_token_expires_on
                        and app.his_token_expires_on < today
                    ):
                        name = app.partner_name
                        app._his_task(
                            app._his_recruiter(),
                            lambda env, name=name: env._("Offer to %s unanswered: link expired", name),
                        )
                        app.his_offer_expired_listed = True
            except Exception:  # pylint: disable=broad-exception-caught
                _logger.exception("Applicant %s: offer follow-up failed", app.id)
        months = self._his_param("cv_retention_months", 6)
        pool_months = self._his_param("cv_retention_pool_months", 24)
        candidates = (
            self.sudo()
            .with_context(active_test=False)
            .search(
                [
                    ("his_is_staff", "=", True),
                    ("his_state", "in", ("refused", "declined")),
                    ("his_retention_listed", "=", False),
                    ("refuse_date", "!=", False),
                ]
            )
        )
        self.env["his.hr.api.request"].sudo().search(
            [("create_date", "<", fields.Datetime.now() - timedelta(days=30))]
        ).unlink()
        for app in candidates:
            keep = pool_months if app.his_pool_consent else months
            if app.refuse_date.date() + relativedelta(months=keep) > today:
                continue
            name = app.partner_name
            app._his_task(
                app._his_company()._his_hr_user("talent"),
                lambda env, name=name: env._("Retention over: delete the CV of %s", name),
            )
            app.his_retention_listed = True
