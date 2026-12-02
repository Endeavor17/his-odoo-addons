from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_qvp_enabled = fields.Boolean(related="company_id.his_hr_qvp_enabled", readonly=False)
    his_hr_retention_enabled = fields.Boolean(related="company_id.his_hr_retention_enabled", readonly=False)
    his_hr_qvp_send_day = fields.Integer(string="QVP sent on day", config_parameter="his_hr.qvp_send_day", default=1)
    his_hr_qvp_reminder_days = fields.Integer(
        string="QVP reminder after (days)", config_parameter="his_hr.qvp_reminder_days", default=7
    )
    his_hr_qvp_green = fields.Integer(string="Green from (%)", config_parameter="his_hr.qvp_green", default=70)
    his_hr_qvp_red = fields.Integer(string="Red below (%)", config_parameter="his_hr.qvp_red", default=50)
    his_hr_qvp_min_respondents = fields.Integer(
        string="Minimum respondents for a team result", config_parameter="his_hr.qvp_min_respondents", default=5
    )
    his_hr_qvp_low_satisfaction = fields.Integer(
        string="Low satisfaction score (out of 5)", config_parameter="his_hr.qvp_low_satisfaction", default=2
    )
    his_hr_qvp_anomaly_signal = fields.Integer(
        string="Unjustified anomalies signal (per month)", config_parameter="his_hr.qvp_anomaly_signal", default=3
    )
    his_hr_qvp_signals_needed = fields.Integer(
        string="Signals for a retention case", config_parameter="his_hr.qvp_signals_needed", default=2
    )
    his_hr_turnover_bands = fields.Char(
        string="Seniority bands (years)", config_parameter="his_hr.turnover_bands", default="1,3,5"
    )
    his_hr_turnover_replacement_factor = fields.Char(
        string="Replacement cost (months of wage)",
        config_parameter="his_hr.turnover_replacement_factor",
        help="Empty: the replacement estimate is left out of the turnover report.",
    )
