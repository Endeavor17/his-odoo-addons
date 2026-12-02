from odoo import _, fields, models
from odoo.addons.his_hr_training.models.his_hr_development_action import KINDS
from odoo.exceptions import UserError


class HisHrMobilityWizard(models.TransientModel):
    """Saisie d'une etape motivee (avis, proposition, refus, nouvelle date),
    puis appel de la methode de la demande, qui controle les droits."""

    _name = "his.hr.mobility.wizard"
    _description = "Mobility Step"

    request_id = fields.Many2one("his.hr.mobility.request", required=True, ondelete="cascade")
    mode = fields.Selection(
        [
            ("opinion", "Opinion"),
            ("propose", "Proposal"),
            ("refuse", "Refusal"),
            ("date", "New Date"),
            ("skip", "Without Opinions"),
        ],
        required=True,
    )
    currency_id = fields.Many2one("res.currency", default=lambda self: self.env.company.currency_id)
    opinion = fields.Selection([("favourable", "Favourable"), ("unfavourable", "Unfavourable")])
    comment = fields.Text()
    effective_date = fields.Date()
    proposed_wage = fields.Monetary()
    trial_period = fields.Integer(string="Trial Period (months)")
    wage_note = fields.Text(string="Why Outside the Salary Grid")
    reason = fields.Text(string="Answer to the Employee")
    action_kind = fields.Selection(KINDS, string="Development Action", default="training")
    action_name = fields.Char(string="Action Description")
    action_theme_id = fields.Many2one("his.hr.training.theme", string="Training Theme")
    action_due_date = fields.Date(string="Action Due")

    def action_confirm(self):
        self.ensure_one()
        req = self.request_id
        if self.mode == "opinion":
            opinion = req.sudo().opinion_ids.filtered(lambda o: o.user_id == self.env.user and o.state == "pending")
            if not opinion:
                raise UserError(_("No opinion is expected from you on this request."))
            opinion.with_env(self.env).action_give(self.opinion, self.comment)
        elif self.mode == "propose":
            req.action_propose(self.effective_date, self.proposed_wage, self.trial_period, self.wage_note)
        elif self.mode == "refuse":
            req.action_refuse(
                self.reason,
                {
                    "kind": self.action_kind,
                    "name": self.action_name,
                    "theme_id": self.action_theme_id.id,
                    "due_date": self.action_due_date,
                },
            )
        elif self.mode == "skip":
            req.action_skip_opinions(self.reason)
        elif self.mode == "date":
            req.action_change_date(self.effective_date)
        return {"type": "ir.actions.act_window_close"}
