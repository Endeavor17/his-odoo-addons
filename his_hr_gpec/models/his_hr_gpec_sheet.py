from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .common import DECISION_KINDS, DIRECTOR, HEAD, SHEET_KINDS, SHEET_STATES, TALENT


class HisHrGpecSheet(models.Model):
    """Fiche d'un departement dans la campagne GPEC : preparation, calibrage,
    validation en lot, decisions du Directeur (spec 6.4)."""

    _name = "his.hr.gpec.sheet"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "GPEC Department Sheet"
    _order = "campaign_id desc, kind, name"

    name = fields.Char(compute="_compute_name", store=True)
    campaign_id = fields.Many2one("his.hr.gpec.campaign", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="campaign_id.company_id", store=True)
    year = fields.Integer(related="campaign_id.year", store=True)
    kind = fields.Selection(SHEET_KINDS, required=True, default="department", readonly=True)
    department_id = fields.Many2one("hr.department", readonly=True, index=True)
    director_run = fields.Boolean(compute="_compute_director_run", store=True, string="Run by the Director")
    manager_user_id = fields.Many2one("res.users", string="Department Manager", readonly=True, index=True)
    state = fields.Selection(SHEET_STATES, default="prepare", required=True, readonly=True, tracking=True)
    calibration_date = fields.Date(string="Calibration Meeting")
    calibration_notes = fields.Text(string="Calibration Minutes")
    return_reasons = fields.Text(string="Returns to Calibration", readonly=True)
    review_ids = fields.One2many("his.hr.gpec.review", "sheet_id", string="Reviews")
    decision_ids = fields.One2many("his.hr.gpec.decision", "sheet_id", string="Department Decisions")
    table_line_ids = fields.One2many("his.hr.gpec.table.line", "sheet_id", string="GPEC Table")
    review_count = fields.Integer(compute="_compute_review_count", compute_sudo=True)
    decided_by_id = fields.Many2one("res.users", string="Decided By", readonly=True)
    decided_on = fields.Date(readonly=True)
    his_can_prepare = fields.Boolean(compute="_compute_his_can")
    his_can_validate = fields.Boolean(compute="_compute_his_can")
    his_can_decide = fields.Boolean(compute="_compute_his_can")

    _campaign_sheet_uniq = models.Constraint(
        "unique(campaign_id, kind, department_id)", "One sheet per department and campaign."
    )

    @api.depends("kind", "department_id")
    def _compute_name(self):
        labels = {
            "management": _("Management"),
            "hr": _("HR Team"),
            "none": _("No Department"),
        }
        for sheet in self:
            sheet.name = sheet.department_id.name if sheet.kind == "department" else labels[sheet.kind]

    @api.depends("kind")
    def _compute_director_run(self):
        for sheet in self:
            sheet.director_run = sheet.kind in ("management", "hr")

    def _compute_review_count(self):
        counts = dict(self.env["his.hr.gpec.review"]._read_group([("sheet_id", "in", self.ids)], ["sheet_id"], ["__count"]))
        for sheet in self:
            sheet.review_count = counts.get(sheet, 0)

    # --- Qui agit ------------------------------------------------------------------

    def _his_can(self, step):
        """step : 'prepare' (remplir, calibrer, soumettre), 'validate', 'decide'."""
        self.ensure_one()
        # Pas de raccourci sudo : les gardes lisent la fiche en sudo, l'utilisateur reste le vrai.
        user = self.env.user
        if self.director_run:
            return user.has_group(DIRECTOR)
        if step == "prepare":
            return user.has_group(TALENT)
        if step == "validate":
            return user.has_group(HEAD)
        return user.has_group(DIRECTOR)

    @api.depends_context("uid")
    @api.depends("state", "director_run")
    def _compute_his_can(self):
        for sheet in self:
            sheet.his_can_prepare = sheet.state in ("prepare", "calibration") and sheet._his_can("prepare")
            sheet.his_can_validate = sheet.state == "validation" and sheet._his_can("validate")
            sheet.his_can_decide = sheet.state == "decision" and sheet._his_can("decide")

    def _his_actor(self, step):
        """Le titulaire qui recoit la tache de l'etape."""
        self.ensure_one()
        company = self.company_id
        if self.director_run or step == "decide":
            return company._his_hr_user("director")
        return company._his_hr_user({"prepare": "talent", "validate": "head"}[step])

    def _his_task(self, user, summary, deadline):
        self.ensure_one()
        self.sudo().activity_schedule(
            "mail.mail_activity_data_todo",
            summary=summary,
            user_id=user.id,
            date_deadline=deadline or fields.Date.context_today(self),
        )

    def _his_close_tasks(self):
        self.sudo().activity_ids.unlink()

    def _his_task_prepare(self):
        for sheet in self:
            user = sheet._his_actor("prepare")
            sheet._his_task(
                user,
                user._his_lang_env()._("GPEC: prepare the reviews of %s", sheet.name),
                sheet.campaign_id.calibration_deadline,
            )

    def _his_check(self, step, states, message):
        self.check_access("read")
        for sheet in self:
            if sheet.state not in states:
                raise UserError(_("%(sheet)s is not at this step.", sheet=sheet.name))
            if not sheet._his_can(step):
                raise AccessError(message)

    def action_open_reviews(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_gpec.action_his_gpec_review")
        action.update({"domain": [("sheet_id", "=", self.id)], "context": {"default_sheet_id": self.id}})
        return action


class HisHrGpecDecision(models.Model):
    """Decision du Directeur pour un departement (GPEC Δ9)."""

    _name = "his.hr.gpec.decision"
    _description = "GPEC Department Decision"
    _order = "sheet_id, id"

    sheet_id = fields.Many2one("his.hr.gpec.sheet", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="sheet_id.company_id", store=True)
    kind = fields.Selection(DECISION_KINDS, required=True, default="recruitment")
    name = fields.Char(string="Description", required=True)
    job_id = fields.Many2one("hr.job", string="Job Position")
    headcount = fields.Integer(default=1)
    theme_id = fields.Many2one("his.hr.training.theme", string="Training Theme")
    routed = fields.Boolean(readonly=True, copy=False)
    training_need_id = fields.Many2one("his.hr.training.need", readonly=True, copy=False)
    plan_line_id = fields.Many2one("his.hr.headcount.plan", string="Headcount Plan Line", readonly=True, copy=False)

    @api.constrains("kind", "job_id", "theme_id", "headcount")
    def _check_kind(self):
        for rec in self:
            if rec.kind == "recruitment" and not rec.job_id:
                raise UserError(_("A recruitment decision names the job."))
            if rec.kind == "training" and not rec.theme_id:
                raise UserError(_("A training decision names the theme."))
            if rec.kind in ("recruitment", "training") and rec.headcount < 1:
                raise UserError(_("The headcount is at least 1."))

    def _his_guard(self):
        if self.env.su:
            return
        for rec in self:
            sheet = rec.sheet_id
            if sheet.state != "decision" or not sheet._his_can("decide"):
                raise AccessError(_("The Director writes the department decisions at the decision step."))

    @api.model_create_multi
    def create(self, vals_list):
        recs = super().create(vals_list)
        recs._his_guard()
        return recs

    def write(self, vals):
        self._his_guard()
        return super().write(vals)

    def unlink(self):
        self._his_guard()
        return super().unlink()
