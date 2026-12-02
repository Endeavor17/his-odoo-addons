from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_mobility_window_start = fields.Date(related="company_id.his_hr_mobility_window_start", readonly=False)
    his_hr_mobility_window_end = fields.Date(related="company_id.his_hr_mobility_window_end", readonly=False)
    his_hr_mobility_min_seniority_months = fields.Integer(
        string="Minimum seniority (months)", config_parameter="his_hr.mobility_min_seniority_months", default=12
    )
    his_hr_mobility_match_threshold = fields.Integer(
        string="Smart Matching threshold (%)", config_parameter="his_hr.mobility_match_threshold", default=60
    )
    his_hr_mobility_study_days = fields.Integer(
        string="Talent study (days)", config_parameter="his_hr.mobility_study_days", default=5
    )
    his_hr_mobility_opinion_days = fields.Integer(
        string="Managers' opinions (days)", config_parameter="his_hr.mobility_opinion_days", default=3
    )
    his_hr_mobility_interest_days = fields.Integer(
        string="Employee answers a proposal (days)", config_parameter="his_hr.mobility_interest_days", default=5
    )
