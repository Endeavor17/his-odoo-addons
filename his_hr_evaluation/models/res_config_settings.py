from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_evaluation_min_seniority_months = fields.Integer(
        string="Evaluation: minimum seniority (months)",
        config_parameter="his_hr.evaluation_min_seniority_months",
        default=3,
    )
    his_hr_evaluation_sign_days = fields.Integer(
        string="Evaluation: days to sign before HR is told",
        config_parameter="his_hr.evaluation_sign_days",
        default=10,
    )
