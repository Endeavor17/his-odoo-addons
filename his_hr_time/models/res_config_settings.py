from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_late_tolerance_minutes = fields.Integer(
        string="Lateness tolerance (minutes)", config_parameter="his_hr.late_tolerance_minutes", default=10
    )
    his_hr_anomaly_response_days = fields.Integer(
        string="Answer an anomaly within (working days)", config_parameter="his_hr.anomaly_response_days", default=2
    )
    his_hr_anomaly_notify = fields.Boolean(
        string="Notify employees and managers of anomalies", config_parameter="his_hr.anomaly_notify"
    )
    his_hr_threshold_unjustified_days = fields.Integer(
        string="Alert above unjustified absence days a month (0 = off)",
        config_parameter="his_hr.threshold_unjustified_days",
    )
    his_hr_threshold_late_count = fields.Integer(
        string="Alert above late arrivals a month (0 = off)", config_parameter="his_hr.threshold_late_count"
    )
    his_hr_overtime_hr_threshold_hours = fields.Integer(
        string="HR Manager approves overtime above (hours a month, 0 = never)",
        config_parameter="his_hr.overtime_hr_threshold_hours",
    )
