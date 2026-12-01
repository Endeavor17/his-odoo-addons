from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_request_window_start = fields.Date(related="company_id.his_hr_request_window_start", readonly=False)
    his_hr_request_window_end = fields.Date(related="company_id.his_hr_request_window_end", readonly=False)
    his_hr_director_decision_days = fields.Integer(
        string="Director decision (days)", config_parameter="his_hr.director_decision_days", default=30
    )
    his_hr_director_reminder_days = fields.Integer(
        string="Director reminder (days before)", config_parameter="his_hr.director_reminder_days", default=7
    )
    his_hr_cv_review_days = fields.Integer(
        string="CV review (days)", config_parameter="his_hr.cv_review_days", default=2
    )
    his_hr_cv_escalation_days = fields.Integer(
        string="CV review escalation (days)", config_parameter="his_hr.cv_escalation_days", default=4
    )
    his_hr_offer_reminder_days = fields.Integer(
        string="Offer reminder (days)", config_parameter="his_hr.offer_reminder_days", default=3
    )
    his_hr_internal_seniority_months = fields.Integer(
        string="Internal seniority (months)", config_parameter="his_hr.internal_seniority_months", default=12
    )
    his_hr_cv_retention_months = fields.Integer(
        string="CV retention (months, to confirm by legal)", config_parameter="his_hr.cv_retention_months", default=6
    )
    his_hr_cv_retention_pool_months = fields.Integer(
        string="CV retention with pool consent (months, to confirm by legal)",
        config_parameter="his_hr.cv_retention_pool_months",
        default=24,
    )
    his_hr_api_allowed_origins = fields.Char(
        string="Website origins allowed", config_parameter="his_hr.api_allowed_origins"
    )
    his_hr_api_rate_ip = fields.Integer(
        string="Applications per address", config_parameter="his_hr.api_rate_ip", default=20
    )
    his_hr_api_rate_email = fields.Integer(
        string="Applications per email", config_parameter="his_hr.api_rate_email", default=3
    )
    his_hr_api_rate_window_minutes = fields.Integer(
        string="Rate window (minutes)", config_parameter="his_hr.api_rate_window_minutes", default=60
    )
    his_hr_api_max_cv_mb = fields.Integer(
        string="CV size limit (MB)", config_parameter="his_hr.api_max_cv_mb", default=5
    )
