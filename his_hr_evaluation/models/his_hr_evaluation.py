from odoo import api, fields, models
from odoo.exceptions import AccessError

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
