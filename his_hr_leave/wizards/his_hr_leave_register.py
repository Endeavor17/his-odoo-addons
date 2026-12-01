from odoo import fields, models


class HisHrLeaveRegister(models.TransientModel):
    _name = "his.hr.leave.register"
    _description = "Legal Leave Register"

    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, required=True)

    def action_print(self):
        return self.env.ref("his_hr_leave.action_report_leave_register").report_action(self)
