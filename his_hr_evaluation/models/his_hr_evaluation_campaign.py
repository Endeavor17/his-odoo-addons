from dateutil.relativedelta import relativedelta
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .common import OPEN_STATES, STATES, TALENT


def _param_int(env, key, default):
    try:
        return int(env["ir.config_parameter"].sudo().get_param(key, default))
    except (TypeError, ValueError):
        return default


class HisHrEvaluationCampaign(models.Model):
    """Campagne annuelle d'une societe : la liste, le lancement, le suivi."""

    _name = "his.hr.evaluation.campaign"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Annual Evaluation Campaign"
    _order = "year desc, id desc"

    name = fields.Char(compute="_compute_name")
    year = fields.Integer(required=True, default=lambda self: fields.Date.today().year)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    period_start = fields.Date(string="Period From", required=True)
    period_end = fields.Date(string="Period To", required=True)
    self_deadline = fields.Date(string="Self-Assessment Deadline", required=True)
    manager_deadline = fields.Date(string="Manager Deadline", required=True)
    hr_deadline = fields.Date(string="HR Opinion Deadline", required=True)
    state = fields.Selection(
        [("draft", "Draft"), ("running", "Running"), ("closed", "Closed")],
        default="draft",
        required=True,
        readonly=True,
        tracking=True,
    )
    evaluation_ids = fields.One2many("his.hr.evaluation", "campaign_id", string="Evaluations")
    count_draft = fields.Integer(compute="_compute_counts", string="To Launch")
    count_self = fields.Integer(compute="_compute_counts", string="Self-Assessment")
    count_manager = fields.Integer(compute="_compute_counts", string="Manager Evaluation")
    count_hr = fields.Integer(compute="_compute_counts", string="HR Opinion")
    count_validation = fields.Integer(compute="_compute_counts", string="Validation")
    count_shared = fields.Integer(compute="_compute_counts", string="To Sign")
    count_done = fields.Integer(compute="_compute_counts", string="Done")
    count_cancelled = fields.Integer(compute="_compute_counts", string="Cancelled")

    _company_year_uniq = models.Constraint("unique(company_id, year)", "One campaign per company and year.")

    @api.depends("year")
    def _compute_name(self):
        for campaign in self:
            campaign.name = self.env._("Annual Evaluation %s", campaign.year or "")

    def _compute_counts(self):
        # En sudo : l'evaluateur suit l'avancement sans lire les auto-evaluations.
        groups = (
            self.env["his.hr.evaluation"]
            .sudo()
            ._read_group([("campaign_id", "in", self.ids)], ["campaign_id", "state"], ["__count"])
        )
        counts = {(c.id, s): n for c, s, n in groups}
        for campaign in self:
            for state, _label in STATES:
                campaign["count_%s" % state] = counts.get((campaign.id, state), 0)

    # --- Preparer, lancer, clore --------------------------------------------------

    def _his_check_hr(self):
        if not (self.env.su or self.env.user.has_group(TALENT)):
            raise AccessError(self.env._("Only HR runs an evaluation campaign."))

    def _his_eligible(self):
        """Salaries actifs de la societe, anciens d'au moins N mois a la fin de la
        periode (date inconnue : retenue, la RH retire), hors periode d'essai."""
        self.ensure_one()
        months = _param_int(self.env, "his_hr.evaluation_min_seniority_months", 3)
        cutoff = self.period_end - relativedelta(months=months)
        today = fields.Date.context_today(self)
        employees = self.env["hr.employee"].sudo().search([("company_id", "=", self.company_id.id)])
        eligible = self.env["hr.employee"]
        for emp in employees:
            first = emp._get_first_contract_date()
            if first and first > cutoff:
                continue
            trial_end = emp.current_version_id.trial_date_end
            if trial_end and trial_end >= today:
                continue
            eligible |= emp
        return eligible

    def action_prepare(self):
        self._his_check_hr()
        for campaign in self.sudo():
            if campaign.state == "closed":
                raise UserError(self.env._("This campaign is closed."))
            listed = campaign.evaluation_ids.employee_id
            missing = campaign._his_eligible() - listed
            self.env["his.hr.evaluation"].sudo().create(
                [{"campaign_id": campaign.id, "employee_id": emp.id} for emp in missing]
            )
        return True

    def action_launch(self):
        self._his_check_hr()
        for campaign in self.sudo():
            if campaign.state == "closed":
                raise UserError(self.env._("This campaign is closed."))
            campaign.state = "running"
            campaign.evaluation_ids.filtered(lambda e: e.state == "draft")._his_start()
        return True

    def action_close(self):
        self._his_check_hr()
        for campaign in self.sudo():
            if campaign.evaluation_ids.filtered(lambda e: e.state in OPEN_STATES):
                raise UserError(
                    self.env._("Some evaluations are still in progress: finish or cancel them before closing.")
                )
            campaign.state = "closed"
        return True

    # --- Ouvertures ----------------------------------------------------------------

    def _his_evaluations_action(self, view_mode="list,form,pivot", context=None):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_evaluation.action_his_hr_evaluation")
        modes = view_mode.split(",")
        action.update(
            {
                "domain": [("campaign_id", "=", self.id)],
                "view_mode": view_mode,
                "views": [(False, mode) for mode in modes],
                "context": dict(context or {}, default_campaign_id=self.id, search_default_not_cancelled=1),
                "name": self.name,
            }
        )
        return action

    def action_open_add(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.hr.evaluation.add",
            "view_mode": "form",
            "target": "new",
            "context": {"default_campaign_id": self.id},
        }

    def action_open_evaluations(self):
        return self._his_evaluations_action()

    def action_open_by_department(self):
        # Cote a cote : les notes par departement (spec 3, but 8).
        return self._his_evaluations_action(
            "pivot,list,form", {"pivot_row_groupby": ["department_id"], "pivot_column_groupby": ["overall_rating"]}
        )

    def action_open_by_evaluator(self):
        return self._his_evaluations_action(
            "pivot,list,form", {"pivot_row_groupby": ["evaluator_id"], "pivot_column_groupby": ["overall_rating"]}
        )
