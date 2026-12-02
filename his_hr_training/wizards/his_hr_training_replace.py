from odoo import fields, models


class HisHrTrainingReplace(models.TransientModel):
    _name = "his.hr.training.replace"
    _description = "Replace Training Participant"

    registration_id = fields.Many2one("event.registration", required=True)
    employee_id = fields.Many2one("hr.employee", string="Replacement", required=True)

    def action_confirm(self):
        self.ensure_one()
        self.registration_id.action_his_replace(self.employee_id)
        return {"type": "ir.actions.act_window_close"}
