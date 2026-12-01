from odoo import fields, models


class HisHrLeaveRefuseWizard(models.TransientModel):
    _name = "his.hr.leave.refuse.wizard"
    _description = "Refuse Time Off With a Reason"

    leave_ids = fields.Many2many("hr.leave", string="Time Off", required=True)
    reason = fields.Char(required=True, help="Sent to the employee.")

    def action_refuse(self):
        self.leave_ids.with_context(his_refuse_reason=self.reason.strip()).action_refuse()
        return {"type": "ir.actions.act_window_close"}
