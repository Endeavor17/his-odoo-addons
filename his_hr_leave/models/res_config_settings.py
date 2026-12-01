from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_leave_approval_hours = fields.Integer(
        string="Manager approval (hours)", config_parameter="his_hr.leave_approval_hours", default=48
    )
    his_hr_leave_escalation_hours = fields.Integer(
        string="Escalation to HR after (hours more)", config_parameter="his_hr.leave_escalation_hours", default=48
    )
    his_hr_leave_reference_month = fields.Integer(
        string="Reference year starts (month)", config_parameter="his_hr.leave_reference_month", default=7
    )
    his_hr_sick_transmission_hours = fields.Integer(
        string="Certificate transmission (hours)", config_parameter="his_hr.sick_transmission_hours", default=48
    )
    his_hr_work_accident_hours = fields.Integer(
        string="Work accident declaration (hours)", config_parameter="his_hr.work_accident_hours", default=48
    )
    his_hr_return_visit_days = fields.Integer(
        string="Return visit alert (days before)", config_parameter="his_hr.return_visit_days", default=5
    )
