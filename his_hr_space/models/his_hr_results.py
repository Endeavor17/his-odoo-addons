from dateutil.relativedelta import relativedelta
from odoo import _, api, fields, models
from odoo.addons.his_hr_training.models.common import param
from odoo.tools.misc import format_date

SESSION_DONE = ("done", "closed")
SESSION_UPCOMING = ("ready", "confirmed")


class HisHrResults(models.TransientModel):
    """Resultats RH du Directeur : la QVP du dernier mois clos par equipe, le dernier
    turnover, la formation de l'annee. Des chiffres a lire ; les courbes restent dans
    Metabase."""

    _name = "his.hr.results"
    _description = "HR Results"
    _transient_max_hours = 24

    qvp_month_label = fields.Char(string="QVP Month", compute="_compute_results")
    qvp_min = fields.Integer(string="Minimum Respondents", compute="_compute_results")
    qvp_result_ids = fields.Many2many("his.hr.qvp.team.result", compute="_compute_results", string="Teams")
    qvp_hidden_count = fields.Integer(string="Teams Below the Minimum", compute="_compute_results")
    turnover_id = fields.Many2one("his.hr.turnover.report", compute="_compute_results")
    turnover_rate = fields.Float(related="turnover_id.rate")
    turnover_departures = fields.Integer(related="turnover_id.departures")
    turnover_headcount = fields.Float(related="turnover_id.headcount_avg")
    turnover_undated = fields.Integer(related="turnover_id.undated_count")
    turnover_currency_id = fields.Many2one(related="turnover_id.currency_id")
    turnover_cost = fields.Monetary(related="turnover_id.total_cost", currency_field="turnover_currency_id")
    currency_id = fields.Many2one("res.currency", compute="_compute_results")
    training_year = fields.Char(string="Training Year", compute="_compute_results")
    training_done = fields.Integer(string="Sessions Held", compute="_compute_results")
    training_upcoming = fields.Integer(string="Sessions Coming", compute="_compute_results")
    training_attended = fields.Integer(string="Participations", compute="_compute_results")
    training_cost = fields.Monetary(
        string="Cost of the Sessions Held", compute="_compute_results", currency_field="currency_id"
    )

    def _compute_display_name(self):
        for results in self:
            results.display_name = _("HR Results")

    @api.depends_context("uid", "lang")
    def _compute_results(self):
        company = [("company_id", "=", self.env.company.id)]
        campaign = self.env["his.hr.qvp.campaign"].search(
            [*company, ("state", "=", "closed")], order="month desc", limit=1
        )
        teams = self.env["his.hr.qvp.team.result"].search([("campaign_id", "=", campaign.id)]) if campaign else None
        teams = teams or self.env["his.hr.qvp.team.result"]
        report = self.env["his.hr.turnover.report"].search(company, order="date_end desc, id desc", limit=1)
        today = fields.Date.context_today(self)
        start = fields.Datetime.to_datetime(today.replace(month=1, day=1))
        end = start + relativedelta(years=1)
        # Des totaux, pas des personnes : comptes en sudo, la regle des sessions varie par role.
        Event = self.env["event.event"].sudo()
        year = [*company, ("his_is_training", "=", True), ("date_begin", ">=", start), ("date_begin", "<", end)]
        done = Event.search([*year, ("his_training_state", "in", SESSION_DONE)])
        attended = (
            self.env["event.registration"].sudo().search_count([("event_id", "in", done.ids), ("state", "=", "done")])
        )
        for results in self:
            results.qvp_month_label = format_date(self.env, campaign.month, date_format="MMMM y") if campaign else False
            results.qvp_min = param(self.env, "qvp_min_respondents", 5)
            results.qvp_result_ids = teams.sorted(lambda t: (not t.enough, -(t.score or 0)))
            results.qvp_hidden_count = len(teams.filtered(lambda t: not t.enough))
            results.turnover_id = report
            results.currency_id = self.env.company.currency_id
            results.training_year = str(today.year)
            results.training_done = len(done)
            results.training_upcoming = Event.search_count(
                [*year, ("date_begin", ">=", fields.Datetime.now()), ("his_training_state", "in", SESSION_UPCOMING)]
            )
            results.training_attended = attended
            results.training_cost = sum(done.mapped("his_cost"))

    def action_his_open(self):
        results = self.create({})
        return {
            "type": "ir.actions.act_window",
            "name": _("HR Results"),
            "res_model": self._name,
            "res_id": results.id,
            "view_mode": "form",
            "views": [(self.env.ref("his_hr_space.his_hr_results_view_form").id, "form")],
            "target": "current",
        }

    def action_his_open_turnover(self):
        self.ensure_one()
        return self.turnover_id.get_formview_action()

    def _his_xml_action(self, xmlid):
        return self.env["ir.actions.act_window"]._for_xml_id(xmlid)

    def action_his_open_qvp(self):
        return self._his_xml_action("his_hr_qvp.action_his_qvp_team_result")

    def action_his_open_training(self):
        return self._his_xml_action("his_hr_training.action_his_training_session")
