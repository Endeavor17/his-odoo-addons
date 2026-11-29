from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_admin_user_id = fields.Many2one(related="company_id.his_hr_admin_user_id", readonly=False)
    his_hr_head_user_id = fields.Many2one(related="company_id.his_hr_head_user_id", readonly=False)
    his_hr_it_user_id = fields.Many2one(related="company_id.his_hr_it_user_id", readonly=False)
    his_hr_payroll_user_id = fields.Many2one(related="company_id.his_hr_payroll_user_id", readonly=False)

    his_hr_deadline_alert_days = fields.Integer(
        string="Alert (days before)", config_parameter="his_hr.deadline_alert_days", default=30
    )
    his_hr_deadline_reminder_days = fields.Integer(
        string="Reminder (days before)", config_parameter="his_hr.deadline_reminder_days", default=15
    )
    his_hr_deadline_escalation_days = fields.Integer(
        string="Escalation (days before)", config_parameter="his_hr.deadline_escalation_days", default=7
    )
    his_hr_ack_expiry_days = fields.Integer(
        string="Personal link validity (days)", config_parameter="his_hr.ack_expiry_days", default=30
    )
    his_hr_cnas_filing_days = fields.Integer(
        string="CNAS reduction filing (days)", config_parameter="his_hr.cnas_filing_days", default=10
    )
    his_hr_cnas_reminder_days = fields.Integer(
        string="CNAS decision reminder (days)", config_parameter="his_hr.cnas_reminder_days", default=15
    )
    his_hr_cnas_exit_days = fields.Integer(
        string="CNAS exit declaration (days)", config_parameter="his_hr.cnas_exit_days", default=10
    )
    his_hr_asset_reminder_days = fields.Integer(
        string="Asset return reminder (days)", config_parameter="his_hr.asset_reminder_days", default=3
    )
