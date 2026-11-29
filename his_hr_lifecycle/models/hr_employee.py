from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    def action_his_open_cnas_reduction(self):
        self.ensure_one()
        start = self.sudo().current_version_id.contract_date_start or fields.Date.today()
        cnas = self.env["his.hr.cnas.reduction"]._his_open_for(self, start)
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.hr.cnas.reduction",
            "res_id": cnas.id,
            "view_mode": "form",
        }

    def action_his_new_departure(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "his.hr.departure",
            "view_mode": "form",
            "context": {"default_employee_id": self.id},
        }
