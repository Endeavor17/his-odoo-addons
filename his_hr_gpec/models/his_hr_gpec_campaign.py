from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .common import SHEET_STATES, TALENT


class HisHrGpecCampaign(models.Model):
    """Campagne GPEC d'une societe et d'une annee, apres l'evaluation annuelle (W2-08)."""

    _name = "his.hr.gpec.campaign"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "GPEC Campaign"
    _order = "year desc, id desc"

    name = fields.Char(compute="_compute_name")
    year = fields.Integer(required=True, default=lambda self: fields.Date.today().year)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    evaluation_campaign_id = fields.Many2one(
        "his.hr.evaluation.campaign",
        string="Annual Evaluation",
        required=True,
        domain="[('company_id', '=', company_id)]",
    )
    calibration_deadline = fields.Date(string="Calibration Done By", required=True)
    validation_deadline = fields.Date(string="Validation By", required=True)
    decision_deadline = fields.Date(string="Decisions By", required=True)
    state = fields.Selection(
        [("draft", "Draft"), ("running", "Running"), ("closed", "Closed")],
        default="draft",
        required=True,
        readonly=True,
        tracking=True,
    )
    sheet_ids = fields.One2many("his.hr.gpec.sheet", "campaign_id", string="Department Sheets")
    review_ids = fields.One2many("his.hr.gpec.review", "campaign_id", string="Reviews")
    table_line_ids = fields.One2many("his.hr.gpec.table.line", "campaign_id", string="GPEC Table")
    sheet_count_prepare = fields.Integer(compute="_compute_counts", string="In Preparation")
    sheet_count_calibration = fields.Integer(compute="_compute_counts", string="In Calibration")
    sheet_count_validation = fields.Integer(compute="_compute_counts", string="To Validate")
    sheet_count_decision = fields.Integer(compute="_compute_counts", string="To Decide")
    sheet_count_done = fields.Integer(compute="_compute_counts", string="Done")
    review_count = fields.Integer(compute="_compute_counts", string="Reviews")

    _company_year_uniq = models.Constraint("unique(company_id, year)", "One GPEC campaign per company and year.")

    @api.depends("year")
    def _compute_name(self):
        for campaign in self:
            campaign.name = self.env._("GPEC %s", campaign.year or "")

    def _compute_counts(self):
        Sheet = self.env["his.hr.gpec.sheet"].sudo()
        groups = Sheet._read_group([("campaign_id", "in", self.ids)], ["campaign_id", "state"], ["__count"])
        counts = {(c.id, s): n for c, s, n in groups}
        reviews = dict(
            self.env["his.hr.gpec.review"]
            .sudo()
            ._read_group([("campaign_id", "in", self.ids)], ["campaign_id"], ["__count"])
        )
        for campaign in self:
            for state, _label in SHEET_STATES:
                campaign["sheet_count_%s" % state] = counts.get((campaign.id, state), 0)
            campaign.review_count = reviews.get(campaign, 0)

    @api.constrains("evaluation_campaign_id", "company_id")
    def _check_evaluation_company(self):
        for campaign in self:
            if campaign.evaluation_campaign_id.company_id != campaign.company_id:
                raise UserError(self.env._("Choose an annual evaluation of the same company."))

    def _his_check_hr(self):
        if not (self.env.su or self.env.user.has_group(TALENT)):
            raise AccessError(self.env._("Only HR runs a GPEC campaign."))

    def write(self, vals):
        if not self.env.su:
            allowed = {"calibration_deadline", "validation_deadline", "decision_deadline"}
            for campaign in self:
                if campaign.state == "draft":
                    allowed = allowed | {"year", "company_id", "evaluation_campaign_id"}
                if set(vals) - allowed:
                    raise AccessError(
                        self.env._(
                            "The state moves by its buttons; the year and the evaluation are set while in draft."
                        )
                    )
        return super().write(vals)

    # --- Placement (spec 6.1) ------------------------------------------------------

    def _his_employees(self):
        """Salaries actifs de la societe, hors vacataires et hors titulaire du role Directeur
        (personne au-dessus de lui pour decider)."""
        self.ensure_one()
        director = self.company_id._his_hr_user("director")
        return (
            self.env["hr.employee"]
            .sudo()
            .search([("company_id", "=", self.company_id.id), ("his_is_vacataire", "=", False)])
            .filtered(lambda e: not (director and e.user_id == director))
        )

    def _his_assign(self):
        """{employe id: (kind, departement id)} : la RH passe par « Equipe RH », le
        responsable d'un departement par le departement parent (ou « Direction »)."""
        self.ensure_one()
        result = {}
        Department = self.env["hr.department"].sudo()
        for emp in self._his_employees():
            dept = emp.department_id
            managed = Department.search([("manager_id", "=", emp.id)], order="id")
            if emp.user_id and emp.user_id.has_group(TALENT):
                result[emp.id] = ("hr", False)
            elif managed:
                # Remonter tant que le parent est aussi dirige par la personne : jamais sur une fiche qu'elle calibre.
                top = dept if dept in managed else managed[0]
                while top.parent_id and top.parent_id.manager_id == emp:
                    top = top.parent_id
                result[emp.id] = ("department", top.parent_id.id) if top.parent_id else ("management", False)
            elif not dept:
                result[emp.id] = ("none", False)
            else:
                result[emp.id] = ("department", dept.id)
        return result

    def _his_sheet_for(self, kind, dept_id):
        self.ensure_one()
        Sheet = self.env["his.hr.gpec.sheet"].sudo()
        sheet = Sheet.search(
            [("campaign_id", "=", self.id), ("kind", "=", kind), ("department_id", "=", dept_id)], limit=1
        )
        dept = self.env["hr.department"].sudo().browse(dept_id)
        if sheet and kind == "department" and sheet.state == "prepare":
            sheet.manager_user_id = dept.manager_id.user_id
        if not sheet:
            # Personne ne suit la fiche du seul fait d'avoir prepare la campagne.
            sheet = Sheet.with_context(mail_create_nosubscribe=True).create(
                {
                    "campaign_id": self.id,
                    "kind": kind,
                    "department_id": dept_id,
                    "manager_user_id": dept.manager_id.user_id.id if kind == "department" else False,
                }
            )
        return sheet

    def action_prepare(self):
        self._his_check_hr()
        for campaign in self.sudo():
            if campaign.state == "closed":
                raise UserError(self.env._("This campaign is closed."))
            evaluations = (
                self.env["his.hr.evaluation"]
                .sudo()
                .search([("campaign_id", "=", campaign.evaluation_campaign_id.id), ("state", "in", ("shared", "done"))])
            )
            by_employee = {ev.employee_id.id: ev for ev in evaluations}
            listed = set(campaign.review_ids.employee_id.ids)
            skipped = []
            for emp_id, (kind, dept_id) in campaign._his_assign().items():
                sheet = campaign._his_sheet_for(kind, dept_id)
                ev = by_employee.get(emp_id)
                if not ev or emp_id in listed:
                    continue
                # Une fiche deja validee ne recoit plus de revue : elle ne serait ni calibree ni decidee.
                if sheet.state not in ("prepare", "calibration"):
                    skipped.append(ev.employee_id.name)
                    continue
                self.env["his.hr.gpec.review"].sudo()._his_create_from(sheet, ev)
            if skipped:
                campaign.message_post(
                    body=self.env._("Not added, their sheet is past calibration: %s", ", ".join(sorted(skipped)))
                )
            if campaign.state == "running":
                campaign.sheet_ids.filtered(lambda s: not s.activity_ids and s.state == "prepare")._his_task_prepare()
        return True

    def action_launch(self):
        self._his_check_hr()
        for campaign in self.sudo():
            if campaign.state != "draft":
                raise UserError(self.env._("Only a draft campaign is launched."))
            if not campaign.sheet_ids:
                raise UserError(self.env._("Prepare the campaign first."))
            campaign.state = "running"
            campaign.sheet_ids._his_task_prepare()
        return True

    def action_refresh_table(self):
        self._his_check_hr_or_director()
        self.sudo()._his_build_table()
        return True

    def _his_check_hr_or_director(self):
        if not (
            self.env.su
            or self.env.user.has_group(TALENT)
            or self.env.user.has_group("his_hr_dossier.group_hr_director")
        ):
            raise AccessError(self.env._("Only HR or the Director refreshes the GPEC table."))

    def _his_build_table(self):
        """Rebatit les lignes des fiches pas encore decidees : une fiche decidee garde sa photo."""
        self.env["his.hr.gpec.table.line"]._his_build(self.sheet_ids.filtered(lambda s: s.state != "done"))

    def action_close(self):
        self._his_check_hr()
        for campaign in self.sudo():
            if campaign.sheet_ids.filtered(lambda s: s.state != "done"):
                raise UserError(self.env._("Every department sheet must be decided before closing."))
            campaign.state = "closed"
        return True

    # --- Ouvertures ----------------------------------------------------------------

    def _his_reviews_action(self, view_mode="list,form", context=None):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_gpec.action_his_gpec_review")
        action.update({"domain": [("campaign_id", "=", self.id)], "view_mode": view_mode, "context": context or {}})
        return action

    def action_open_reviews(self):
        return self._his_reviews_action()

    def action_open_ninebox(self):
        return self._his_reviews_action(
            "pivot,list,form", {"pivot_row_groupby": ["performance"], "pivot_column_groupby": ["potential"]}
        )

    def action_open_by_category(self):
        return self._his_reviews_action(
            "pivot,list,form", {"pivot_row_groupby": ["department_id"], "pivot_column_groupby": ["category_id"]}
        )
