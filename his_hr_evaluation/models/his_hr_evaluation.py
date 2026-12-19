import base64

from dateutil.relativedelta import relativedelta
from markupsafe import Markup
from odoo import api, fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang
from odoo.exceptions import AccessError, UserError, ValidationError

from .common import (
    ADMIN,
    HEAD,
    OPEN_STATES,
    RATINGS,
    STATES,
    TALENT,
    _his_can_validate,
    _his_guard,
    _his_is_hr_admin_on,
    _his_is_hr_on,
    _is_evaluator,
    _is_own,
)

# Ce que chacun ecrit, et a quelle etape (spec 6).
SELF_FIELDS = {"achievements", "difficulties", "career_wish", "career_comment", "training_wish"}
MANAGER_FIELDS = {"interview_date", "overall_rating", "strengths", "improvements"}
FINAL_FIELDS = {"employee_agrees", "employee_comment"}
PAPER_FIELDS = {"paper_scan", "paper_scan_name"}
HR_CREATE_FIELDS = {"campaign_id", "employee_id", "evaluator_id"}
# Le client web enregistre les lignes par la fiche parente : chaque modele de ligne
# verifie lui-meme creation, ecriture et suppression (relecture finale, C1).
LINE_KEYS = {
    "line_ids",
    "objective_ids",
    "review_objective_ids",
    "next_objective_ids",
    "recommendation_ids",
    "recommendation_review_ids",
}


class HisHrEvaluation(models.Model):
    """Evaluation annuelle d'une salariee : auto-evaluation, evaluation du
    responsable et recommandations, avis RH, validation, signature."""

    _name = "his.hr.evaluation"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Annual Evaluation"
    _order = "year desc, employee_id"

    name = fields.Char(compute="_compute_name")
    campaign_id = fields.Many2one(
        "his.hr.evaluation.campaign", required=True, index=True, ondelete="restrict", readonly=True
    )
    company_id = fields.Many2one(related="campaign_id.company_id", store=True, index=True)
    year = fields.Integer(related="campaign_id.year", store=True)
    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="restrict", readonly=True)
    department_id = fields.Many2one("hr.department", readonly=True)
    job_id = fields.Many2one("hr.job", string="Job Position", readonly=True)
    evaluator_id = fields.Many2one("res.users", string="Evaluator", index=True)
    state = fields.Selection(STATES, default="draft", required=True, readonly=True, tracking=True, copy=False)
    self_skipped = fields.Boolean(string="Self-Assessment Not Submitted", readonly=True)

    # Partie de la salariee
    achievements = fields.Text(string="My Achievements")
    difficulties = fields.Text(string="Difficulties Met")
    career_wish = fields.Selection(
        [
            ("stay", "Stay in My Job"),
            ("promotion", "Promotion"),
            ("transfer", "Transfer"),
            ("job_change", "Job Change"),
        ],
        string="Career Wish",
    )
    career_comment = fields.Text(string="About My Career Wish")
    training_wish = fields.Text(string="Training I Would Like")

    # Partie du responsable
    interview_date = fields.Date(string="Interview Date")
    overall_rating = fields.Selection(RATINGS, string="Overall Rating")
    strengths = fields.Text()
    improvements = fields.Text(string="Areas to Improve")

    line_ids = fields.One2many("his.hr.evaluation.line", "evaluation_id", string="Criteria")
    objective_ids = fields.One2many("his.hr.evaluation.objective", "evaluation_id", string="Objectives")
    # Deux listes a l'ecran : celle de l'an dernier (notee), celle de l'an prochain (ecrite par le responsable).
    review_objective_ids = fields.One2many(
        "his.hr.evaluation.objective",
        "evaluation_id",
        string="Last Year's Objectives",
        domain=[("kind", "=", "review")],
    )
    next_objective_ids = fields.One2many(
        "his.hr.evaluation.objective",
        "evaluation_id",
        string="Next Year's Objectives",
        domain=[("kind", "=", "next")],
        context={"default_kind": "next"},
    )
    recommendation_ids = fields.One2many("his.hr.evaluation.recommendation", "evaluation_id", string="Recommendations")
    # Meme liste pour l'avis RH et la lecture : ni ajout ni suppression (seul l'evaluateur en ajoute).
    recommendation_review_ids = fields.One2many(
        "his.hr.evaluation.recommendation", "evaluation_id", string="Recommendations (Review)"
    )
    private_id = fields.Many2one("his.hr.evaluation.private", string="Confidential Part", readonly=True)
    review_id = fields.Many2one("his.hr.evaluation.review", string="HR Review", readonly=True)

    # Fin : lecture et signature
    employee_agrees = fields.Selection(
        [("agree", "I Agree"), ("disagree", "I Disagree")],
        string="Employee's Position",
    )
    employee_comment = fields.Text(string="Employee's Comment")
    signed_on = fields.Datetime(readonly=True, copy=False)
    signed_by_id = fields.Many2one("res.users", string="Signed By", readonly=True, copy=False)
    signed_pdf = fields.Binary(string="Signed Evaluation", attachment=True, readonly=True, copy=False)
    signed_pdf_name = fields.Char(readonly=True, copy=False)
    paper_scan = fields.Binary(string="Signed Paper (Scan)", attachment=True, copy=False)
    paper_scan_name = fields.Char(copy=False)
    validated_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    validated_on = fields.Date(readonly=True, copy=False)
    late_notified = fields.Boolean(readonly=True, copy=False)
    unsigned_notified = fields.Boolean(readonly=True, copy=False)

    # Ce que la personne connectee peut faire (affichage seulement : le droit est verifie cote serveur)
    his_is_employee = fields.Boolean(compute="_compute_his_actor")
    his_is_evaluator = fields.Boolean(compute="_compute_his_actor")
    his_is_hr = fields.Boolean(compute="_compute_his_actor")
    his_can_validate = fields.Boolean(compute="_compute_his_actor")
    his_is_hr_admin = fields.Boolean(compute="_compute_his_actor")

    _employee_campaign_uniq = models.Constraint(
        "unique(campaign_id, employee_id)", "One evaluation per employee and campaign."
    )

    @api.depends("employee_id", "year")
    def _compute_name(self):
        for ev in self:
            ev.name = "%s %s" % (ev.employee_id.sudo().name or "", ev.year or "")

    @api.depends_context("uid")
    def _compute_his_actor(self):
        env = self.env
        for ev in self:
            ev.his_is_employee = _is_own(env, ev)
            ev.his_is_evaluator = _is_evaluator(env, ev)
            ev.his_is_hr = _his_is_hr_on(env, ev)
            ev.his_can_validate = _his_can_validate(env, ev)
            ev.his_is_hr_admin = _his_is_hr_admin_on(env, ev)

    # --- Qui ecrit quoi ---------------------------------------------------------

    def _his_allowed(self):
        env = self.env
        state = self.sudo().state
        allowed = set()
        if _is_own(env, self):
            allowed |= {"self": SELF_FIELDS, "shared": FINAL_FIELDS}.get(state, set())
        if _is_evaluator(env, self) and state == "manager":
            allowed |= MANAGER_FIELDS
        if _his_is_hr_on(env, self) and state in ("draft", "self", "manager"):
            allowed |= {"evaluator_id"}
        if _his_is_hr_admin_on(env, self) and state == "shared":
            allowed |= PAPER_FIELDS
        return allowed

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                campaign = self.env["his.hr.evaluation.campaign"].sudo().browse(vals.get("campaign_id"))
                if (
                    not self.env.user.has_group("his_hr_dossier.group_hr_talent")
                    or set(vals) - HR_CREATE_FIELDS
                    or campaign.state == "closed"
                    or self.env["hr.employee"].sudo().browse(vals.get("employee_id")).user_id == self.env.user
                ):
                    raise AccessError(self.env._("Only HR adds an employee to a campaign."))
        evaluations = super().create(vals_list)
        for ev in evaluations.sudo():
            ev.write({"department_id": ev.employee_id.department_id.id, "job_id": ev.employee_id.job_id.id})
        return evaluations

    def write(self, vals):
        _his_guard(self, set(vals) - LINE_KEYS, lambda ev: ev._his_allowed())
        old = {ev.id: ev.sudo().evaluator_id for ev in self} if "evaluator_id" in vals else {}
        res = super().write(vals)
        for ev in self.sudo().filtered(lambda e: e.id in old and e.evaluator_id != old[e.id]):
            # L'ancien evaluateur perd l'acces : sa tache passe au nouveau, et il ne suit plus la fiche.
            ev.activity_ids.filtered(lambda a, u=old[ev.id]: a.user_id == u).write({"user_id": ev.evaluator_id.id})
            ev.message_unsubscribe(partner_ids=old[ev.id].partner_id.ids)
        return res

    @api.constrains("evaluator_id", "state")
    def _check_evaluator(self):
        for ev in self:
            if ev.state in ("draft", "cancelled"):
                continue
            if not ev.evaluator_id or (ev.employee_id.user_id and ev.evaluator_id == ev.employee_id.user_id):
                raise ValidationError(self.env._("Choose an evaluator other than the employee."))

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft_by_hr(self):
        if self.env.su:
            return
        for ev in self:
            if ev.state != "draft" or not _his_is_hr_on(self.env, ev):
                raise AccessError(self.env._("Only HR removes an employee from a campaign, before launch."))

    # --- Lancement ----------------------------------------------------------------

    def _his_default_evaluator(self):
        """Le compte du responsable ; sinon (ou si c'est elle) la Responsable RH ;
        si c'est elle, le Directeur (spec 5.3)."""
        self.ensure_one()
        emp = self.employee_id.sudo()
        company = emp.company_id or self.env.company
        own = emp.user_id
        user = emp.parent_id.user_id.filtered("active")
        if not user or user == own:
            user = company._his_hr_user("head")
        if user == own:
            user = company._his_hr_user("director")
        return user

    def _his_activity(self, user, summary, deadline=None):
        """Une tache, dans la langue de la personne."""
        self.ensure_one()
        return self.sudo().activity_schedule(
            "mail.mail_activity_data_todo",
            date_deadline=deadline or fields.Date.context_today(self),
            summary=summary,
            user_id=user.id,
        )

    def _his_close_activities(self):
        self.sudo().activity_ids.action_feedback()

    def _his_start(self):
        """Lance des evaluations au brouillon : evaluateur, criteres, objectifs de
        l'an dernier, parties confidentielle et RH, premiere tache."""
        Criterion = self.env["his.hr.evaluation.criterion"].sudo()
        for ev in self.sudo():
            if ev.state != "draft":
                continue
            if ev.campaign_id.state != "running":
                raise UserError(self.env._("Launch the campaign first."))
            emp = ev.employee_id
            criteria = Criterion.search([])
            if not emp.child_ids:
                criteria = criteria.filtered(lambda c: not c.managers_only)
            previous = ev.search(
                [
                    ("employee_id", "=", emp.id),
                    ("state", "in", ("shared", "done")),
                    ("year", "<", ev.year),
                ],
                order="year desc",
                limit=1,
            )
            ev.write(
                {
                    "evaluator_id": ev.evaluator_id.id or ev._his_default_evaluator().id,
                    "department_id": emp.department_id.id,
                    "job_id": emp.job_id.id,
                    "line_ids": [(0, 0, {"criterion_id": c.id, "sequence": c.sequence}) for c in criteria],
                    "objective_ids": [
                        (0, 0, {"kind": "review", "name": o.name, "measure": o.measure})
                        for o in previous.objective_ids.filtered(lambda o: o.kind == "next")
                    ],
                }
            )
            ev.private_id = ev.env["his.hr.evaluation.private"].create({"evaluation_id": ev.id})
            ev.review_id = ev.env["his.hr.evaluation.review"].create({"evaluation_id": ev.id})
            if emp.user_id.active:
                ev.state = "self"
                ev._his_activity(
                    emp.user_id,
                    emp.user_id._his_lang_env()._("Fill in your annual evaluation (self-assessment)"),
                    ev.campaign_id.self_deadline,
                )
            else:
                ev._his_to_manager()

    def action_start(self):
        self.check_access("read")
        if not all(_his_is_hr_on(self.env, ev) for ev in self):
            raise AccessError(self.env._("Only HR starts an evaluation."))
        self._his_start()
        return True

    def _his_to_manager(self, skipped=False):
        """Passe a l'evaluateur : la tache de la salariee se ferme (elle ne lit plus
        la fiche jusqu'au partage), celle de l'evaluateur s'ouvre."""
        for ev in self.sudo():
            ev._his_close_activities()
            # Elle ne lit plus la fiche jusqu'au partage : elle ne recoit pas non plus ses messages.
            ev.message_unsubscribe(partner_ids=ev.employee_id.user_id.partner_id.ids)
            ev.write({"state": "manager", "self_skipped": skipped})
            ev._his_activity(
                ev.evaluator_id,
                ev.evaluator_id._his_lang_env()._("Evaluate %s (annual evaluation)", ev.employee_id.name),
                ev.campaign_id.manager_deadline,
            )

    # --- Ouvertures ----------------------------------------------------------------

    def _his_open_side(self, record):
        self.ensure_one()
        record.check_access("read")
        return {
            "type": "ir.actions.act_window",
            "res_model": record._name,
            "res_id": record.id,
            "view_mode": "form",
            "target": "new",
        }

    def action_open_private(self):
        return self._his_open_side(self.private_id)

    def action_open_review(self):
        return self._his_open_side(self.review_id)

    # --- Les etapes -------------------------------------------------------------------

    def _his_holder(self, role):
        return (self.employee_id.sudo().company_id or self.env.company)._his_hr_user(role)

    def _his_pick(self, roles, group=None):
        """Le premier titulaire des roles qui n'est pas la personne evaluee ; sinon un
        autre membre du groupe ; sinon le Directeur. Jamais de tache a la personne
        evaluee sur sa propre fiche (relecture finale, I6)."""
        self.ensure_one()
        own = self.employee_id.sudo().user_id
        for role in roles:
            user = self._his_holder(role)
            if user != own:
                return user
        if group:
            others = self.env.ref(group).sudo().all_user_ids.filtered(lambda u: u.active and u != own)
            if others:
                return others.sorted("id")[0]
        return self._his_holder("director")

    def _his_opinion_user(self):
        """Talent donne l'avis ; sur l'evaluation du titulaire Talent, la Responsable RH."""
        return self._his_pick(("talent", "head"), TALENT)

    def _his_validator_user(self):
        """La Responsable RH valide ; sur sa propre evaluation, le Directeur."""
        return self._his_pick(("head", "director"), HEAD)

    def _his_refuse(self, test, message):
        # Un bouton appele par son id ne verifie pas l'acces : la fiche doit etre lisible (autre societe).
        self.check_access("read")
        for ev in self:
            if not (self.env.su or test(ev)):
                raise AccessError(message)

    def action_submit_self(self):
        self._his_refuse(
            lambda ev: _is_own(self.env, ev) and ev.state == "self",
            self.env._("Only the employee sends her self-assessment, during the self-assessment."),
        )
        for ev in self.sudo():
            if ev.line_ids.filtered(lambda line: not line.self_rating) or ev.objective_ids.filtered(
                lambda o: o.kind == "review" and not o.self_rating
            ):
                raise UserError(self.env._("Rate every criterion and last year's objectives before sending."))
        self._his_to_manager()
        # Elle ne lit plus la fiche jusqu'au partage : retour a sa liste, pas un rechargement refuse.
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_evaluation.action_his_hr_evaluation_mine")
        return dict(action, target="main")

    def action_submit_manager(self):
        self._his_refuse(
            lambda ev: _is_evaluator(self.env, ev) and ev.state == "manager",
            self.env._("Only the evaluator sends the evaluation, at the manager's step."),
        )
        for ev in self.sudo():
            if (
                ev.line_ids.filtered(lambda line: not line.manager_rating)
                or ev.objective_ids.filtered(lambda o: o.kind == "review" and not o.manager_rating)
                or not ev.overall_rating
                or not ev.interview_date
            ):
                raise UserError(
                    self.env._(
                        "Rate every criterion and last year's objectives, give the overall rating "
                        "and the interview date before sending."
                    )
                )
        for ev in self.sudo():
            ev._his_close_activities()
            ev.state = "hr"
            user = ev._his_opinion_user()
            ev._his_activity(
                user,
                user._his_lang_env()._("Give HR's opinion on the evaluation of %s", ev.employee_id.name),
                ev.campaign_id.hr_deadline,
            )
        return True

    def action_send_validation(self):
        self._his_refuse(
            lambda ev: _his_is_hr_on(self.env, ev) and ev.state == "hr",
            self.env._("Only HR sends an evaluation for validation, never its own."),
        )
        for ev in self.sudo():
            if ev.recommendation_ids.filtered(lambda r: not r.hr_status):
                raise UserError(self.env._("Say for each recommendation whether HR keeps it."))
        for ev in self.sudo():
            ev._his_close_activities()
            ev.state = "validation"
            user = ev._his_validator_user()
            ev._his_activity(user, user._his_lang_env()._("Validate the evaluation of %s", ev.employee_id.name))
        return True

    def action_open_return(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.hr.evaluation.return",
            "view_mode": "form",
            "target": "new",
            "context": {"default_evaluation_id": self.id},
        }

    def action_return_to_manager(self, reason):
        self._his_refuse(
            lambda ev: _his_is_hr_on(self.env, ev) and ev.state in ("hr", "validation"),
            self.env._("Only HR returns an evaluation to the manager, never its own."),
        )
        today = fields.Date.context_today(self)
        for ev in self.sudo():
            before = ev.private_id.return_reasons
            line = "%s: %s" % (today, reason)
            ev.private_id.return_reasons = "%s\n%s" % (before, line) if before else line
            ev._his_close_activities()
            ev.state = "manager"
            # Message neutre : l'historique est lu par la salariee une fois partagee.
            ev.message_post(body=self.env._("Returned to the evaluator."), subtype_xmlid="mail.mt_note")
            ev._his_activity(
                ev.evaluator_id,
                ev.evaluator_id._his_lang_env()._(
                    "Complete the evaluation of %s (returned by HR: see the confidential part)", ev.employee_id.name
                ),
                ev.campaign_id.manager_deadline,
            )
        return True

    def action_validate(self):
        # Tout ou rien : on verifie chaque fiche avant d'en valider une.
        self._his_refuse(
            lambda ev: _his_can_validate(self.env, ev),
            self.env._("Only the HR Manager or the Director validates, never their own evaluation."),
        )
        if self.filtered(lambda ev: ev.sudo().state != "validation"):
            raise UserError(self.env._("Only evaluations waiting for validation can be validated."))
        today = fields.Date.context_today(self)
        days = int(self.env["ir.config_parameter"].sudo().get_param("his_hr.evaluation_sign_days", 10) or 10)
        for ev in self.sudo():
            ev._his_close_activities()
            ev._his_route()
            ev.write({"state": "shared", "validated_by_id": self.env.uid, "validated_on": today})
            emp_user = ev.employee_id.user_id
            if emp_user.active:
                ev.message_subscribe(partner_ids=emp_user.partner_id.ids)
                ev._his_activity(
                    emp_user,
                    emp_user._his_lang_env()._("Read and sign your annual evaluation"),
                    today + relativedelta(days=days),
                )
            else:
                ev._his_ask_paper()
            ev.message_post(
                body=Markup("<p>%s</p>") % self.env._("The annual evaluation is validated."),
                partner_ids=ev.evaluator_id.partner_id.ids,
                subtype_xmlid="mail.mt_note",
            )
        return True

    def _his_ask_paper(self):
        for ev in self.sudo():
            admin = ev._his_pick(("admin", "head", "director"), ADMIN)
            ev._his_activity(
                admin, admin._his_lang_env()._("Get the annual evaluation of %s signed on paper", ev.employee_id.name)
            )
            ev.unsigned_notified = True

    def _his_route(self):
        """Chaque recommandation retenue devient une action de developpement (spec 5.4)."""
        Action = self.env["his.hr.development.action"].sudo()
        due = fields.Date.context_today(self) + relativedelta(months=3)
        for ev in self.sudo():
            owners = {
                "training": ev._his_holder("training"),
                "mobility": ev._his_holder("talent"),
            }
            for rec in ev.recommendation_ids.filtered(lambda r: r.hr_status == "kept" and not r.action_id):
                rec.action_id = Action.create(
                    {
                        "employee_id": ev.employee_id.id,
                        "kind": rec.kind,
                        "name": rec.name,
                        "owner_id": owners.get(rec.kind, ev.evaluator_id).id,
                        "due_date": due,
                        "origin": "evaluation",
                        "theme_id": rec.theme_id.id,
                    }
                )

    def action_cancel(self):
        self._his_refuse(
            lambda ev: _his_is_hr_on(self.env, ev), self.env._("Only HR cancels an evaluation, never its own.")
        )
        if self.filtered(lambda ev: ev.sudo().state not in ("draft", *OPEN_STATES)):
            raise UserError(self.env._("A validated evaluation cannot be cancelled."))
        for ev in self.sudo():
            ev._his_close_activities()
            ev.state = "cancelled"
        return True

    # --- Lecture et signature -----------------------------------------------------------

    REPORT = "his_hr_evaluation.report_annual_evaluation"

    def action_print(self):
        return self.env.ref("his_hr_evaluation.action_report_annual_evaluation").report_action(self)

    def action_sign(self):
        self._his_refuse(
            lambda ev: _is_own(self.env, ev) and ev.state == "shared",
            self.env._("Only the employee signs her evaluation, once it is shared."),
        )
        if self.filtered(lambda ev: ev.employee_agrees not in ("agree", "disagree")):
            raise UserError(self.env._("Say whether you agree with the evaluation before signing."))
        for ev in self.sudo():
            emp = ev.employee_id
            lang = his_lang(self.env, emp.user_id.lang, emp.work_contact_id.lang)
            ev.write({"signed_on": fields.Datetime.now(), "signed_by_id": self.env.uid})
            # Rendu apres la date de signature, pour qu'elle figure sur le document.
            pdf, _fmt = (
                self.env["ir.actions.report"].sudo().with_context(lang=lang)._render_qweb_pdf(self.REPORT, ev.ids)
            )
            ev.write({"signed_pdf": base64.b64encode(pdf), "signed_pdf_name": "%s.pdf" % ev.name})
            ev._his_finish()
            if ev.employee_agrees == "disagree":
                head = ev._his_pick(("head", "director"), HEAD)
                ev._his_activity(
                    head, head._his_lang_env()._("%s disagrees with the annual evaluation: follow up", emp.name)
                )
        return True

    def action_signed_on_paper(self):
        self._his_refuse(
            lambda ev: _his_is_hr_admin_on(self.env, ev) and ev.state == "shared",
            self.env._("Only HR Administration records a paper signature."),
        )
        if self.filtered(lambda ev: not ev.paper_scan):
            raise UserError(self.env._("Attach the scan of the signed paper first."))
        # Sur papier, l'accord et le commentaire sont sur le scan : le champ reste vide.
        self.sudo()._his_finish()
        return True

    def _his_finish(self):
        """Signee : terminee, et une ligne neutre au CV interne, lu par tout le
        personnel (aucune note, comme la revue de contrat)."""
        for ev in self.sudo():
            ev._his_close_activities()
            ev.state = "done"
            user = ev.employee_id.user_id
            label = (user._his_lang_env() if user else self.env)._("Annual evaluation %s", ev.year)
            self.env["hr.resume.line"].sudo().create(
                {"employee_id": ev.employee_id.id, "name": label, "date_start": fields.Date.context_today(self)}
            )

    # --- Tache planifiee ----------------------------------------------------------------

    @api.model
    def _cron_his_evaluation(self, today=None):
        today = today or fields.Date.context_today(self)
        Ev = self.sudo()
        late_self = Ev.search([("state", "=", "self"), ("campaign_id.self_deadline", "<", today)])
        for ev in late_self:
            ev.message_post(
                body=self.env._("Self-assessment not submitted by the deadline."), subtype_xmlid="mail.mt_note"
            )
        late_self._his_to_manager(skipped=True)
        for ev in Ev.search(
            [("state", "=", "manager"), ("campaign_id.manager_deadline", "<", today), ("late_notified", "=", False)]
        ):
            head = ev._his_pick(("head", "director"), HEAD)
            ev._his_activity(head, head._his_lang_env()._("Late annual evaluation: %s", ev.employee_id.name))
            ev.late_notified = True
        days = int(self.env["ir.config_parameter"].sudo().get_param("his_hr.evaluation_sign_days", 10) or 10)
        Ev.search(
            [
                ("state", "=", "shared"),
                ("unsigned_notified", "=", False),
                ("validated_on", "<=", today - relativedelta(days=days)),
            ]
        )._his_ask_paper()
