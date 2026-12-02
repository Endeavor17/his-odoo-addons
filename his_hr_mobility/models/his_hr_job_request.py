from odoo import models


class HisHrJobRequest(models.Model):
    _inherit = "his.hr.job.request"

    def _his_approve(self):
        res = super()._his_approve()
        # Poste approuve a pourvoir : le Smart Matching cherche d'abord en interne (Rec. 34).
        self.sudo().job_id.filtered("his_staff")._his_refresh_suggestions()
        return res

    def action_decide(self):
        res = super().action_decide()
        self.sudo().filtered(
            lambda r: r.decision == "mobility" and r.state == "other"
        ).job_id._his_refresh_suggestions()
        return res
