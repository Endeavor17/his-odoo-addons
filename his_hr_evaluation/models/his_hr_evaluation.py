from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .common import (
    RATINGS,
    STATES,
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
    recommendation_ids = fields.One2many(
        "his.hr.evaluation.recommendation", "evaluation_id", string="Recommendations"
    )
    private_id = fields.Many2one("his.hr.evaluation.private", string="Confidential Part", readonly=True)
    review_id = fields.Many2one("his.hr.evaluation.review", string="HR Review", readonly=True)

    # Fin : lecture et signature
    employee_agrees = fields.Selection(
        [("agree", "I Agree"), ("disagree", "I Disagree"), ("not_stated", "Not Stated")],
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
        _his_guard(self, vals, lambda ev: ev._his_allowed())
        return super().write(vals)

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
                    "line_ids": [
                        (0, 0, {"criterion_id": c.id, "name": c.name, "sequence": c.sequence}) for c in criteria
                    ],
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
        if not all(_his_is_hr_on(self.env, ev) for ev in self):
            raise AccessError(self.env._("Only HR starts an evaluation."))
        self._his_start()
        return True

    def _his_to_manager(self, skipped=False):
        """Passe a l'evaluateur : la tache de la salariee se ferme (elle ne lit plus
        la fiche jusqu'au partage), celle de l'evaluateur s'ouvre."""
        for ev in self.sudo():
            ev._his_close_activities()
            ev.write({"state": "manager", "self_skipped": skipped})
            ev._his_activity(
                ev.evaluator_id,
                ev.evaluator_id._his_lang_env()._("Evaluate %s (annual evaluation)", ev.employee_id.name),
                ev.campaign_id.manager_deadline,
            )
