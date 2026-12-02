from odoo import fields, models


class SurveySurvey(models.Model):
    _inherit = "survey.survey"

    survey_type = fields.Selection(
        selection_add=[("his_qvp", "Quality of Work Life")], ondelete={"his_qvp": "set default"}
    )


class SurveyUserInput(models.Model):
    _inherit = "survey.user_input"

    def _notify_new_participation_subscribers(self):
        # Qui a repondu a la QVP ne s'annonce a personne (relecture M1).
        qvp = self.filtered(lambda i: i.survey_id.survey_type == "his_qvp")
        return super(SurveyUserInput, self - qvp)._notify_new_participation_subscribers()

    def _mark_done(self):
        res = super()._mark_done()
        self.env["his.hr.qvp.answer"].sudo().search([("user_input_id", "in", self.ids)])._his_record()
        return res
