from markupsafe import Markup
from odoo import _, fields, models


class HisHrFollowup(models.Model):
    """Questionnaire de suivi a 1, 3 et 6 mois (W2-10 Δ6), a la recrue et a sa
    responsable. Remplace le questionnaire a J+30 de p.3 Δ9. Lu par le
    Recrutement et la Responsable RH seulement."""

    _name = "his.hr.followup"
    _description = "Newcomer Follow-up"
    _order = "hiring_id, months, respondent"

    hiring_id = fields.Many2one("his.hr.hiring", required=True, index=True, ondelete="cascade")
    employee_id = fields.Many2one(related="hiring_id.employee_id", store=True)
    months = fields.Integer(required=True)
    respondent = fields.Selection([("recruit", "Newcomer"), ("manager", "Manager")], required=True)
    survey_input_id = fields.Many2one("survey.user_input", string="Answers", readonly=True)
    answered = fields.Boolean(compute="_compute_answered")
    sent_on = fields.Date(readonly=True)

    _followup_uniq = models.Constraint("unique(hiring_id, months, respondent)", "This follow-up was already sent.")

    def _compute_answered(self):
        for follow in self:
            follow.answered = follow.sudo().survey_input_id.state == "done"

    def _his_link(self):
        answer = self.survey_input_id
        return answer.get_base_url() + answer.get_start_url()

    def _his_mail_recruit(self, email):
        self.env["mail.mail"].sudo().create(
            {
                "subject": _("How are your first %s months at HIS?", self.months),
                "email_to": email,
                "body_html": Markup("<p>%s</p><p><a href='%s'>%s</a></p>")
                % (
                    _("Tell us how your integration is going. It takes two minutes."),
                    self._his_link(),
                    _("Answer"),
                ),
                "model": self._name,
                "res_id": self.id,
            }
        )
