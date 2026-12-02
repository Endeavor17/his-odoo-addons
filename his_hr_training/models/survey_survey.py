from odoo import fields, models


class SurveySurvey(models.Model):
    _inherit = "survey.survey"

    his_training_event_ids = fields.One2many("event.event", "his_evaluation_survey_id", string="Training Sessions")
