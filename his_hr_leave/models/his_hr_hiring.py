from odoo import models


class HisHrHiring(models.Model):
    _inherit = "his.hr.hiring"

    def _his_setup(self):
        res = super()._his_setup()
        # Chaque salarie a un compte (vague 2) : la recrue aussi, des la signature.
        self.sudo().employee_id._his_ensure_user()
        return res
