from odoo import fields, models

# Reglages ou 0 a un sens (pas de delai, escalade au debut, alerte coupee) : Odoo efface un
# entier a 0, et le defaut revenait.
HIS_ZERO_ALLOWED = (
    "his_hr_overtime_notice_hours",
    "his_hr_overtime_decision_lead_hours",
    "his_hr_overtime_recurring_months",
)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    def set_values(self):
        res = super().set_values()
        params = self.env["ir.config_parameter"].sudo()
        for name in HIS_ZERO_ALLOWED:
            if self[name] == 0:
                params.set_param(self._fields[name].config_parameter, "0")
        return res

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
    his_hr_overtime_notice_hours = fields.Integer(
        string="Request overtime at least (hours before it starts, 0 = no notice)",
        config_parameter="his_hr.overtime_notice_hours",
        default=24,
    )
    his_hr_overtime_daily_max_hours = fields.Integer(
        string="Working day at most (hours, overtime included)",
        config_parameter="his_hr.overtime_daily_max_hours",
        default=12,
    )
    his_hr_overtime_weekly_max_hours = fields.Integer(
        string="Overtime at most (hours a week)", config_parameter="his_hr.overtime_weekly_max_hours", default=8
    )
    his_hr_overtime_monthly_max_hours = fields.Integer(
        string="Overtime at most (hours a month, 0 = no cap)", config_parameter="his_hr.overtime_monthly_max_hours"
    )
    his_hr_overtime_decision_lead_hours = fields.Integer(
        string="Escalate an undecided request (hours before it starts, 0 = when it starts)",
        config_parameter="his_hr.overtime_decision_lead_hours",
        default=4,
    )
    his_hr_overtime_recurring_months = fields.Integer(
        string="Alert when a reason recurs (months in a row, 0 = off)",
        config_parameter="his_hr.overtime_recurring_months",
        default=3,
    )
    his_hr_overtime_deviation_hours = fields.Integer(
        string="Manager answers an overtime deviation within (hours)",
        config_parameter="his_hr.overtime_deviation_hours",
        default=48,
    )
    his_hr_overtime_auto_validate = fields.Boolean(
        string="Validate overtime weeks without deviation automatically (otherwise HR validates each week)",
        config_parameter="his_hr.overtime_auto_validate",
    )
    his_hr_recovery_plan_days = fields.Integer(
        string="Plan a recovery within (days)", config_parameter="his_hr.recovery_plan_days", default=15
    )
    his_hr_recovery_take_days = fields.Integer(
        string="Take a recovery within (days, then the director decides)",
        config_parameter="his_hr.recovery_take_days",
        default=30,
    )
    his_hr_recovery_reminder_days = fields.Integer(
        string="Remind the manager without a recovery date after (days)",
        config_parameter="his_hr.recovery_reminder_days",
        default=7,
    )
