from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .common import HEAD, _his_guard, _his_is_hr_on, _is_evaluator, _is_own


def _side_create_guard(model):
    if not model.env.su:
        raise AccessError(model.env._("This part is created with the evaluation."))


class HisHrEvaluationPrivate(models.Model):
    """Partie confidentielle : lue par l'evaluateur et la RH, jamais par la salariee.
    La GPEC la lira (prime, renouvellement)."""

    _name = "his.hr.evaluation.private"
    _description = "Evaluation Confidential Part"

    evaluation_id = fields.Many2one("his.hr.evaluation", required=True, index=True, ondelete="cascade")
    incentive = fields.Selection(
        [("none", "None"), ("financial", "Financial Incentive"), ("recognition", "Recognition")],
        string="Incentive",
    )
    incentive_comment = fields.Text(string="Incentive Comment")
    renewal = fields.Selection(
        [("renew", "Renew"), ("end", "Do Not Renew"), ("none", "No Opinion")], string="Contract Renewal"
    )
    renewal_comment = fields.Text(string="Renewal Comment")
    return_reasons = fields.Text(string="Returns to the Manager", readonly=True)
    his_can_edit = fields.Boolean(compute="_compute_his_can_edit")

    _evaluation_uniq = models.Constraint("unique(evaluation_id)", "One confidential part per evaluation.")

    @api.depends_context("uid")
    def _compute_his_can_edit(self):
        for rec in self:
            ev = rec.sudo().evaluation_id
            rec.his_can_edit = _is_evaluator(rec.env, ev) and ev.state == "manager"

    @api.model_create_multi
    def create(self, vals_list):
        _side_create_guard(self)
        return super().create(vals_list)

    def write(self, vals):
        def allowed(rec):
            ev = rec.sudo().evaluation_id
            if _is_evaluator(rec.env, ev) and ev.state == "manager":
                return {"incentive", "incentive_comment", "renewal", "renewal_comment"}
            return set()

        _his_guard(self, vals, allowed)
        return super().write(vals)

    def _compute_display_name(self):
        for rec in self:
            rec.display_name = self.env._("Confidential part")


class HisHrEvaluationReview(models.Model):
    """Avis RH : la RH seule, jamais la salariee ni l'evaluateur."""

    _name = "his.hr.evaluation.review"
    _description = "Evaluation HR Review"

    evaluation_id = fields.Many2one("his.hr.evaluation", required=True, index=True, ondelete="cascade")
    opinion = fields.Text(string="HR Opinion")
    recommendation_notes = fields.Text(string="Notes on the Recommendations")
    his_can_edit = fields.Boolean(compute="_compute_his_can_edit")

    _evaluation_uniq = models.Constraint("unique(evaluation_id)", "One HR review per evaluation.")

    def _his_allowed(self):
        ev = self.sudo().evaluation_id
        env = self.env
        if (_his_is_hr_on(env, ev) and ev.state == "hr") or (
            env.user.has_group(HEAD) and not _is_own(env, ev) and ev.state == "validation"
        ):
            return {"opinion", "recommendation_notes"}
        return set()

    @api.depends_context("uid")
    def _compute_his_can_edit(self):
        for rec in self:
            rec.his_can_edit = bool(rec._his_allowed())

    @api.model_create_multi
    def create(self, vals_list):
        _side_create_guard(self)
        return super().create(vals_list)

    def write(self, vals):
        _his_guard(self, vals, lambda rec: rec._his_allowed())
        return super().write(vals)

    def _compute_display_name(self):
        for rec in self:
            rec.display_name = self.env._("HR review")


class HisHrEvaluationReturn(models.TransientModel):
    """Renvoi au responsable : le motif va dans la partie confidentielle."""

    _name = "his.hr.evaluation.return"
    _description = "Return an Evaluation to the Manager"

    evaluation_id = fields.Many2one("his.hr.evaluation", required=True)
    reason = fields.Text(required=True)

    def action_confirm(self):
        self.ensure_one()
        self.evaluation_id.action_return_to_manager(self.reason)
        return {"type": "ir.actions.act_window_close"}


class HisHrEvaluationAdd(models.TransientModel):
    """Ajout a la main (spec 5.1) : une arrivee recente, une personne en essai..."""

    _name = "his.hr.evaluation.add"
    _description = "Add Employees to an Evaluation Campaign"

    campaign_id = fields.Many2one("his.hr.evaluation.campaign", required=True)
    company_id = fields.Many2one(related="campaign_id.company_id")
    employee_ids = fields.Many2many(
        "hr.employee", string="Employees", required=True, domain="[('company_id', '=', company_id)]"
    )

    def action_confirm(self):
        self.ensure_one()
        campaign = self.campaign_id
        campaign.check_access("read")
        if not self.env.user.has_group("his_hr_dossier.group_hr_talent"):
            raise AccessError(self.env._("Only HR adds an employee to a campaign."))
        if campaign.state == "closed":
            raise UserError(self.env._("This campaign is closed."))
        if self.employee_ids.filtered(lambda e: e.company_id != campaign.company_id):
            raise UserError(self.env._("Add only employees of the campaign's company."))
        listed = campaign.sudo().evaluation_ids.employee_id
        new = self.env["his.hr.evaluation"].create(
            [{"campaign_id": campaign.id, "employee_id": emp.id} for emp in self.employee_ids - listed]
        )
        if campaign.state == "running":
            new.action_start()
        return {"type": "ir.actions.act_window_close"}
