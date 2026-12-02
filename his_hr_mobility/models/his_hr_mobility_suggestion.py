from odoo import _, fields, models
from odoo.addons.his_hr_training.models.common import param
from odoo.exceptions import AccessError, UserError


class HisHrMobilitySuggestion(models.Model):
    """Smart Matching (W2-09 Δ2, Rec. 34) : un salarie dont les competences
    couvrent celles d'un poste a pourvoir. Talent et la Responsable RH seuls."""

    _name = "his.hr.mobility.suggestion"
    _description = "Mobility Suggestion"
    _order = "state, score desc, id"

    job_id = fields.Many2one("hr.job", required=True, ondelete="cascade", index=True)
    employee_id = fields.Many2one("hr.employee", required=True, ondelete="cascade", index=True)
    score = fields.Integer(string="Matching (%)")
    matching_skill_ids = fields.Many2many("hr.skill", "his_mobility_suggestion_matching_rel", string="Matching Skills")
    missing_skill_ids = fields.Many2many("hr.skill", "his_mobility_suggestion_missing_rel", string="Missing Skills")
    seniority_months = fields.Integer(string="Seniority (months)")
    state = fields.Selection(
        [("suggested", "Suggested"), ("proposed", "Proposed"), ("dismissed", "Dismissed")],
        default="suggested",
        required=True,
    )
    request_id = fields.Many2one("his.hr.mobility.request", readonly=True)

    _job_employee_uniq = models.Constraint("unique(job_id, employee_id)", "One suggestion per employee and position.")

    def _his_check_talent(self):
        if not (self.env.su or self.env.user.has_group("his_hr_dossier.group_hr_talent")):
            raise AccessError(_("Only Talent Acquisition handles suggestions."))

    def action_dismiss(self):
        self._his_check_talent()
        self.filtered(lambda s: s.state == "suggested").write({"state": "dismissed"})

    def action_propose(self):
        """Le salarie est interroge d'abord (« interesse ? ») : son responsable
        n'en entend parler qu'une fois qu'il a accepte."""
        self._his_check_talent()
        days = param(self.env, "mobility_interest_days", 5)
        for sugg in self.sudo().filtered(lambda s: s.state == "suggested"):
            user = sugg.employee_id.user_id
            if not user:
                raise UserError(
                    _("%s has no user: talk to them, then create the request yourself.", sugg.employee_id.name)
                )
            req = (
                self.env["his.hr.mobility.request"]
                .sudo()
                .create(
                    {
                        "employee_id": sugg.employee_id.id,
                        "kind": "job_change",
                        "target_job_id": sugg.job_id.id,
                        "origin": "suggestion",
                        "requester_id": self.env.uid,
                        "suggestion_id": sugg.id,
                    }
                )
            )
            req._his_set_due(days, "interest")
            req._his_task(
                user,
                user._his_lang_env()._("Are you interested in the position %s?", sugg.job_id.name),
                req.due_date,
            )
            sugg.write({"state": "proposed", "request_id": req.id})
        return True
