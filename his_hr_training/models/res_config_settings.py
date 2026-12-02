from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_training_exception_hours = fields.Integer(
        string="Exception approval (hours)", config_parameter="his_hr.training_exception_hours", default=72
    )
    his_hr_training_confirm_hours = fields.Integer(
        string="Managers confirm participants (hours)", config_parameter="his_hr.training_confirm_hours", default=48
    )
    his_hr_training_order_hours = fields.Integer(
        string="Finance issues the order (hours)", config_parameter="his_hr.training_order_hours", default=48
    )
    his_hr_training_ack_hours = fields.Integer(
        string="Invitation reminder after (hours)", config_parameter="his_hr.training_ack_hours", default=48
    )
    his_hr_training_evaluation_days = fields.Integer(
        string="Hot evaluation sent (days after)", config_parameter="his_hr.training_evaluation_days", default=1
    )
    his_hr_training_report_days = fields.Integer(
        string="Training report due (days after)", config_parameter="his_hr.training_report_days", default=2
    )
    his_hr_training_cost_tolerance = fields.Float(
        string="Cost tolerance over the plan line (%)", config_parameter="his_hr.training_cost_tolerance", default=0
    )
    his_hr_training_docs_school = fields.Char(
        string="Documents: approved school",
        config_parameter="his_hr.training_docs_school",
        default="proforma,technical_sheet,trainer_cv,approval",
    )
    his_hr_training_docs_htc = fields.Char(
        string="Documents: HTC",
        config_parameter="his_hr.training_docs_htc",
        default="proforma,technical_sheet,trainer_cv",
    )
    his_hr_training_docs_inhouse = fields.Char(
        string="Documents: in-house",
        config_parameter="his_hr.training_docs_inhouse",
        default="technical_sheet",
    )
