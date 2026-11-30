from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_admin_user_id = fields.Many2one(related="company_id.his_hr_admin_user_id", readonly=False)
    his_hr_head_user_id = fields.Many2one(related="company_id.his_hr_head_user_id", readonly=False)
    his_hr_it_user_id = fields.Many2one(related="company_id.his_hr_it_user_id", readonly=False)
    his_hr_payroll_user_id = fields.Many2one(related="company_id.his_hr_payroll_user_id", readonly=False)
    his_hr_training_user_id = fields.Many2one(related="company_id.his_hr_training_user_id", readonly=False)
    his_hr_attendance_user_id = fields.Many2one(related="company_id.his_hr_attendance_user_id", readonly=False)
    his_hr_talent_user_id = fields.Many2one(related="company_id.his_hr_talent_user_id", readonly=False)
    his_hr_director_user_id = fields.Many2one(related="company_id.his_hr_director_user_id", readonly=False)
    his_hr_announcement_channel_id = fields.Many2one(
        related="company_id.his_hr_announcement_channel_id", readonly=False
    )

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
    his_hr_hiring_reminder_days = fields.Integer(
        string="Hiring documents reminder (days)", config_parameter="his_hr.hiring_reminder_days", default=3
    )
    his_hr_hiring_escalation_days = fields.Integer(
        string="Hiring documents escalation (days)", config_parameter="his_hr.hiring_escalation_days", default=6
    )
    his_hr_upload_max_mb = fields.Integer(
        string="Largest uploaded file (MB)", config_parameter="his_hr.upload_max_mb", default=10
    )
    his_hr_medical_visit_days = fields.Integer(
        string="Hiring medical visit (days after start)", config_parameter="his_hr.medical_visit_days", default=30
    )
    his_hr_cohort_list_days = fields.Integer(
        string="Participant list to the HR Manager (days before)",
        config_parameter="his_hr.cohort_list_days",
        default=10,
    )
    his_hr_cohort_objection_days = fields.Integer(
        string="Objections until (days before)", config_parameter="his_hr.cohort_objection_days", default=5
    )
    his_hr_cohort_welcome_days = fields.Integer(
        string="Invitations and announcement (days before)", config_parameter="his_hr.cohort_welcome_days", default=7
    )
    his_hr_followup_months = fields.Char(
        string="Follow-up surveys (months after start)", config_parameter="his_hr.followup_months", default="1,3,6"
    )
