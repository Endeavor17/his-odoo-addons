from odoo import models
from odoo.tools import html2plaintext


class HisHrJobRequest(models.Model):
    _inherit = "his.hr.job.request"

    def action_decide(self):
        res = super().action_decide()
        self.sudo().filtered(lambda r: r.decision == "training" and r.state == "other")._his_training_need()
        return res

    def _his_training_need(self):
        """Une demande de poste tranchee « formation » devient un besoin (W2-07 Δ1)."""
        Need = self.env["his.hr.training.need"].sudo()
        for req in self:
            if Need.search_count([("job_request_id", "=", req.id)], limit=1):
                continue
            Need.create(
                {
                    "name": req.job_title,
                    "department_id": req.department_id.id,
                    "headcount": req.headcount or 1,
                    "source": "job_request",
                    "job_request_id": req.id,
                    "company_id": req.company_id.id,
                    "note": html2plaintext(req.decision_note or ""),
                }
            )
