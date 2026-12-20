from odoo import _, api, fields, models
from odoo.addons.his_hr_evaluation.models.common import RATINGS
from odoo.exceptions import AccessError, UserError, ValidationError

from .common import ACTION_KINDS, HR_READ, POTENTIALS, TALENT

FILL_KEYS = {"kind", "name", "theme_id"}
TALENT_FIELDS = {
    "potential",
    "category_id",
    "category_comment",
    "opinion",
    "test_needed",
    "survey_id",
    "test_in_person",
    "test_result",
}
CAREER_WISHES = [
    ("stay", "Stay in My Job"),
    ("promotion", "Promotion"),
    ("transfer", "Transfer"),
    ("job_change", "Job Change"),
]


def _is_own(env, review):
    user = review.sudo().employee_id.user_id
    return bool(user) and user == env.user


def _can_fill(env, review):
    """Talent (ou le Directeur sur une fiche qu'il conduit) en preparation et calibrage, jamais sur sa revue."""
    sheet = review.sudo().sheet_id
    return sheet.state in ("prepare", "calibration") and sheet._his_can("prepare") and not _is_own(env, review)


class HisHrGpecReview(models.Model):
    """Revue GPEC d'un salarie : performance (evaluation), potentiel, categorie,
    ecarts de competences, test de niveau, actions proposees (spec 6.3)."""

    _name = "his.hr.gpec.review"
    _inherit = ["mail.thread"]
    _description = "GPEC Review"
    _order = "sheet_id, employee_id"
    _rec_name = "employee_id"

    campaign_id = fields.Many2one("his.hr.gpec.campaign", required=True, index=True, ondelete="cascade", readonly=True)
    sheet_id = fields.Many2one("his.hr.gpec.sheet", required=True, index=True, ondelete="cascade", readonly=True)
    company_id = fields.Many2one(related="campaign_id.company_id", store=True)
    year = fields.Integer(related="campaign_id.year", store=True)
    sheet_state = fields.Selection(related="sheet_id.state", string="Step")
    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="cascade", readonly=True)
    department_id = fields.Many2one("hr.department", readonly=True)
    job_id = fields.Many2one("hr.job", string="Job Position", readonly=True)
    evaluation_id = fields.Many2one("his.hr.evaluation", string="Annual Evaluation", readonly=True)
    performance = fields.Selection(RATINGS, readonly=True)
    career_wish = fields.Selection(CAREER_WISHES, readonly=True)

    potential = fields.Selection(
        POTENTIALS, tracking=True, help="Learning speed, ambition, range of jobs the person could hold."
    )
    proposed_category_id = fields.Many2one(
        "his.hr.gpec.category", string="Proposed Category", compute="_compute_proposed_category", store=True
    )
    category_id = fields.Many2one("his.hr.gpec.category", string="Category", tracking=True)
    category_color = fields.Integer(related="category_id.color")
    category_comment = fields.Text(string="Why Another Category")
    opinion = fields.Text(string="Talent's Opinion", groups=HR_READ)

    test_needed = fields.Boolean(string="Level Test Needed", groups=HR_READ)
    survey_id = fields.Many2one("survey.survey", string="Level Test", groups=HR_READ)
    test_answer_id = fields.Many2one("survey.user_input", string="Test Answer", readonly=True, groups=HR_READ)
    test_score = fields.Float(compute="_compute_test_score", compute_sudo=True, groups=HR_READ)
    test_in_person = fields.Boolean(string="Test Taken in Person", groups=HR_READ)
    test_result = fields.Text(string="Test Result", groups=HR_READ)

    gap_state = fields.Selection(
        [("gap", "Gap"), ("ok", "No Gap"), ("unknown", "No Required Skills")], string="Skill Gap", readonly=True
    )
    gap_skill_ids = fields.Many2many(
        "hr.skill", "his_gpec_review_gap_rel", string="Missing or Below Level", readonly=True
    )
    matching_score = fields.Integer(string="Matching Score (%)", readonly=True)

    eval_incentive = fields.Selection(
        [("none", "None"), ("financial", "Financial Incentive"), ("recognition", "Recognition")],
        string="Evaluator's Incentive Recommendation",
        compute="_compute_eval",
        groups=HR_READ,
    )
    eval_incentive_comment = fields.Text(compute="_compute_eval", groups=HR_READ, string="Incentive Comment")
    eval_renewal = fields.Selection(
        [("renew", "Renew"), ("end", "Do Not Renew"), ("none", "No Opinion")],
        string="Evaluator's Renewal Recommendation",
        compute="_compute_eval",
        groups=HR_READ,
    )
    eval_renewal_comment = fields.Text(compute="_compute_eval", groups=HR_READ, string="Renewal Comment")
    eval_hr_opinion = fields.Text(compute="_compute_eval", groups=HR_READ, string="HR Opinion on the Evaluation")
    open_action_ids = fields.Many2many(
        "his.hr.development.action",
        compute="_compute_open_actions",
        compute_sudo=True,
        groups=TALENT,
        string="Open Development Actions",
    )
    previous_category_id = fields.Many2one(
        "his.hr.gpec.category", compute="_compute_previous", groups=HR_READ, string="Last Year's Category"
    )

    action_ids = fields.One2many("his.hr.gpec.action", "review_id", string="Proposed Actions")
    non_renewal_approved = fields.Boolean(readonly=True, copy=False, groups=HR_READ)
    his_can_fill = fields.Boolean(compute="_compute_his_can")
    his_can_decide = fields.Boolean(compute="_compute_his_can")

    _campaign_employee_uniq = models.Constraint(
        "unique(campaign_id, employee_id)", "One GPEC review per employee and campaign."
    )

    # --- Calculs -------------------------------------------------------------------

    @api.depends("performance", "potential")
    def _compute_proposed_category(self):
        Grid = self.env["his.hr.gpec.grid"]
        for rec in self:
            rec.proposed_category_id = Grid._his_category(rec.performance, rec.potential)

    @api.constrains("category_id", "category_comment")
    def _check_category_comment(self):
        for rec in self:
            if (
                rec.category_id
                and rec.proposed_category_id
                and rec.category_id != rec.proposed_category_id
                and not (rec.category_comment or "").strip()
            ):
                raise ValidationError(_("Explain why %s gets another category than the grid's.", rec.employee_id.name))

    @api.depends("test_answer_id.scoring_percentage", "test_answer_id.state")
    def _compute_test_score(self):
        for rec in self:
            answer = rec.test_answer_id
            rec.test_score = answer.scoring_percentage if answer and answer.state == "done" else 0.0

    def _compute_open_actions(self):
        Action = self.env["his.hr.development.action"]
        for rec in self:
            rec.open_action_ids = Action.search([("employee_id", "=", rec.employee_id.id), ("state", "=", "open")])

    @api.depends_context("uid")
    def _compute_previous(self):
        # Sous les regles du lecteur : jamais une categorie tiree d'une fiche du Directeur pour la RH.
        Review = self.env["his.hr.gpec.review"]
        for rec in self:
            previous = Review.search(
                [("employee_id", "=", rec.employee_id.id), ("year", "<", rec.year), ("category_id", "!=", False)],
                order="year desc",
                limit=1,
            )
            rec.previous_category_id = previous.category_id

    @api.depends_context("uid")
    def _compute_eval(self):
        for rec in self:
            ev = rec.sudo().evaluation_id
            private = ev.private_id
            rec.eval_incentive = private.incentive
            rec.eval_incentive_comment = private.incentive_comment
            rec.eval_renewal = private.renewal
            rec.eval_renewal_comment = private.renewal_comment
            rec.eval_hr_opinion = ev.review_id.opinion

    @api.depends_context("uid")
    @api.depends("sheet_id.state")
    def _compute_his_can(self):
        for rec in self:
            sheet = rec.sudo().sheet_id
            rec.his_can_fill = _can_fill(self.env, rec)
            rec.his_can_decide = sheet.state == "decision" and sheet._his_can("decide") and not _is_own(self.env, rec)

    def _his_gaps(self):
        """Definition de la formation (besoin « ecart de competence ») : une competence
        exigee du poste absente ou sous son niveau. Sans competence exigee : inconnu."""
        self.ensure_one()
        emp = self.employee_id.sudo()
        job = self.job_id.sudo()
        required = job.current_job_skill_ids
        if not required:
            return "unknown", self.env["hr.skill"], 0
        levels = {s.skill_id: s.level_progress for s in emp.current_employee_skill_ids}
        missing = required.filtered(lambda r: levels.get(r.skill_id, -1) < r.level_progress).skill_id
        score = job._his_matching_score(emp)
        return ("gap" if missing else "ok"), missing, score

    def _his_store_gaps(self):
        for rec in self.sudo():
            state, skills, score = rec._his_gaps()
            rec.write({"gap_state": state, "gap_skill_ids": [(6, 0, skills.ids)], "matching_score": score})

    def action_refresh_gaps(self):
        for rec in self:
            if not _can_fill(self.env, rec):
                raise AccessError(_("Only the person preparing the review refreshes it."))
        self._his_store_gaps()
        return True

    # --- Creation depuis l'evaluation (spec 6.1) ------------------------------------

    @api.model
    def _his_create_from(self, sheet, ev):
        emp = ev.employee_id.sudo()
        review = (
            self.sudo()
            .with_context(mail_create_nosubscribe=True)
            .create(
                {
                    "campaign_id": sheet.campaign_id.id,
                    "sheet_id": sheet.id,
                    "employee_id": emp.id,
                    "department_id": emp.department_id.id,
                    "job_id": emp.job_id.id,
                    "evaluation_id": ev.id,
                    "performance": ev.overall_rating,
                    "career_wish": ev.career_wish,
                }
            )
        )
        review._his_store_gaps()
        private = ev.sudo().private_id
        lines = []
        if private.incentive in ("financial", "recognition"):
            lines.append(
                {
                    "kind": private.incentive,
                    "name": private.incentive_comment or _("Recommended by the evaluator"),
                    "from_evaluation": True,
                }
            )
        if private.renewal == "end":
            if review._his_contract_end():
                lines.append(
                    {
                        "kind": "non_renewal",
                        "name": private.renewal_comment or _("Recommended by the evaluator"),
                        "from_evaluation": True,
                    }
                )
            else:
                review.opinion = _(
                    "The evaluator recommends not renewing the contract, but the contract has no end date: %s",
                    private.renewal_comment or "",
                )
        if lines:
            self.env["his.hr.gpec.action"].sudo().create([dict(line, review_id=review.id) for line in lines])
        return review

    def _his_contract_end(self):
        return self.sudo().employee_id.current_version_id.contract_date_end

    # --- Gardes ----------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            raise AccessError(_("GPEC reviews are created by preparing the campaign."))
        return super().create(vals_list)

    def write(self, vals):
        # Le client web enregistre les lignes par le parent : chaque ligne se garde elle-meme.
        keys = set(vals) - {"action_ids"}
        if not self.env.su and keys:
            for rec in self:
                if keys - TALENT_FIELDS or not _can_fill(self.env, rec):
                    raise AccessError(_("This GPEC review is not yours to change at this step."))
        res = super().write(vals)
        # La grille propose la categorie (Δ4) ; une categorie choisie dans le meme appel l'emporte.
        if {"potential", "performance"} & vals.keys() and "category_id" not in vals:
            for rec in self:
                rec.sudo().category_id = rec.proposed_category_id
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_never_by_hand(self):
        if not self.env.su:
            raise AccessError(_("A GPEC review is removed with its campaign."))

    # --- Test de niveau (Δ3) --------------------------------------------------------

    def action_send_test(self):
        self.ensure_one()
        if not _can_fill(self.env, self):
            raise AccessError(_("Only the person preparing the review sends the level test."))
        rec = self.sudo()
        if not rec.survey_id:
            raise UserError(_("Choose the level test (a survey) first."))
        emp = rec.employee_id
        if emp.user_id:
            answer = rec.survey_id._create_answer(user=emp.user_id, check_attempts=False)
        elif emp.work_email:
            answer = rec.survey_id._create_answer(email=emp.work_email, check_attempts=False)
        else:
            raise UserError(_("%s has neither an account nor a work email: record an in-person test.", emp.name))
        rec.write({"test_answer_id": answer.id, "test_needed": True})
        template = self.env.ref("survey.mail_template_user_input_invite", raise_if_not_found=False)
        if template:
            template.sudo().send_mail(answer.id, force_send=False)
        return True


class HisHrGpecAction(models.Model):
    """Action proposee par Talent (Akram : formation, coaching, mobilite, prime,
    non-renouvellement), decidee par le Directeur."""

    _name = "his.hr.gpec.action"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "GPEC Proposed Action"
    _order = "review_id, id"

    review_id = fields.Many2one("his.hr.gpec.review", required=True, index=True, ondelete="cascade")
    sheet_id = fields.Many2one(related="review_id.sheet_id", store=True, index=True)
    employee_id = fields.Many2one(related="review_id.employee_id", store=True)
    company_id = fields.Many2one(related="review_id.company_id", store=True)
    kind = fields.Selection(ACTION_KINDS, required=True, default="training")
    name = fields.Char(string="Description", required=True)
    theme_id = fields.Many2one("his.hr.training.theme", string="Training Theme")
    decision = fields.Selection([("approved", "Approved"), ("rejected", "Rejected")], string="Director's Decision")
    from_evaluation = fields.Boolean(readonly=True)
    development_action_id = fields.Many2one("his.hr.development.action", readonly=True, copy=False)
    activity_done = fields.Boolean(readonly=True, copy=False)

    @api.constrains("kind", "theme_id", "review_id")
    def _check_kind(self):
        for rec in self:
            if rec.kind == "training" and not rec.theme_id:
                raise ValidationError(_("Choose the training theme of %s.", rec.name))
            if rec.kind == "non_renewal" and not rec.review_id._his_contract_end():
                raise ValidationError(
                    _("%s's contract has no end date: there is nothing not to renew.", rec.employee_id.name)
                )

    def _his_allowed(self, vals, review=None):
        review = (review or self.review_id).sudo()
        keys = set(vals)
        if keys and keys <= {"decision"}:
            return (
                review.sheet_id.state == "decision"
                and review.sheet_id._his_can("decide")
                and not _is_own(self.env, review)
            )
        return keys <= FILL_KEYS and _can_fill(self.env, review)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            Review = self.env["his.hr.gpec.review"]
            for vals in vals_list:
                review_id = vals.get("review_id") or self.env.context.get("default_review_id")
                # Le client envoie aussi les champs vides de la liste : seules les valeurs posees comptent.
                given = {k for k, v in vals.items() if v and k != "review_id"}
                if not review_id or not self._his_allowed(given, Review.browse(review_id)):
                    raise AccessError(_("Actions are proposed while preparing or calibrating the review."))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            for rec in self:
                if not rec._his_allowed(vals):
                    raise AccessError(_("This action is not yours to change at this step."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_while_preparing(self):
        if not self.env.su:
            for rec in self:
                if rec.from_evaluation or not rec._his_allowed({"kind"}):
                    raise AccessError(
                        _(
                            "Actions are removed while preparing or calibrating the review; the Director rejects those from the evaluation."
                        )
                    )
