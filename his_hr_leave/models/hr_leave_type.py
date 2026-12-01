from odoo import fields, models


class HrLeaveType(models.Model):
    _inherit = "hr.leave.type"

    his_calendar_days = fields.Boolean(
        string="Count Calendar Days",
        help="Every day between the first and the last day counts, weekends included (Loi 90-11 art. 41). "
        "Public holidays are left out unless 'Public Holiday Included' is set. To validate.",
    )
    his_certificate = fields.Boolean(
        string="Medical Certificate",
        help="Sick leave, work accident, maternity: the certificate goes to the employee file, "
        "never readable by the manager.",
    )
    his_return_visit = fields.Boolean(string="Return-to-Work Visit", help="A return visit is organised before the end.")
    his_return_min_days = fields.Integer(
        string="Return Visit From (days)", help="Only for an absence at least this long. To validate."
    )
    his_non_accruing = fields.Boolean(
        string="Stops Annual Leave Accrual",
        help="Days of this type do not earn annual leave (unpaid leave). To validate.",
    )
    his_conformity_plan_id = fields.Many2one(
        "mail.activity.plan", string="Conformity Checklist", help="Launched for HR Administration at declaration."
    )
    his_procedure_plan_id = fields.Many2one(
        "mail.activity.plan", string="Procedures", help="Social procedures for this absence type (Adm. 25)."
    )
