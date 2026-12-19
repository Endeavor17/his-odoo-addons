from odoo import api, fields, models

from .common import STATES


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
        groups = self.env["his.hr.evaluation"].sudo()._read_group(
            [("campaign_id", "in", self.ids)], ["campaign_id", "state"], ["__count"]
        )
        counts = {(c.id, s): n for c, s, n in groups}
        for campaign in self:
            for state, _label in STATES:
                campaign["count_%s" % state] = counts.get((campaign.id, state), 0)
