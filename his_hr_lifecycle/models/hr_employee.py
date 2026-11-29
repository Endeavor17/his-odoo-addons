from odoo import _, fields, models
from odoo.exceptions import AccessError


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    def action_his_open_cnas_reduction(self):
        self.ensure_one()
        # Le dossier est cree en sudo : le droit se verifie ici.
        if not self.env.user.has_group("his_hr_dossier.group_hr_admin"):
            raise AccessError(_("Only HR Administration opens a CNAS reduction file."))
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
