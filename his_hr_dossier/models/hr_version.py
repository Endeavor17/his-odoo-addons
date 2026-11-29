from odoo import api, models

_DEADLINE_FIELDS = {"trial_date_end", "contract_date_end", "employee_id", "date_version", "active"}


class HrVersion(models.Model):
    _inherit = "hr.version"

    @api.model_create_multi
    def create(self, vals_list):
        versions = super().create(vals_list)
        versions.employee_id._his_sync_contract_deadlines()
        return versions

    def write(self, vals):
        employees = self.employee_id
        res = super().write(vals)
        if _DEADLINE_FIELDS & set(vals):
            (employees | self.employee_id)._his_sync_contract_deadlines()
        return res
