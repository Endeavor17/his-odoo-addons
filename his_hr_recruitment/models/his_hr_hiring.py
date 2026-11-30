from odoo import fields, models


class HisHrHiring(models.Model):
    _inherit = "his.hr.hiring"

    applicant_id = fields.Many2one("hr.applicant", string="Application", readonly=True, copy=False)

    def _his_setup(self):
        res = super()._his_setup()
        hiring = self.sudo()
        if hiring.applicant_id and hiring.employee_id:
            hiring.applicant_id.employee_id = hiring.employee_id
        return res
