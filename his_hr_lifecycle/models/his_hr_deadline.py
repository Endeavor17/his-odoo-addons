from odoo import models

CONTRACT_KINDS = ("trial_end", "contract_end")


class HisHrDeadline(models.Model):
    _inherit = "his.hr.deadline"

    def _his_review(self):
        return self.env["his.hr.contract.review"].sudo().search([("deadline_id", "=", self.id)], limit=1)

    def _his_on_alert(self):
        if self.kind in CONTRACT_KINDS:
            self.env["his.hr.contract.review"]._his_open_for_deadline(self)
        return super()._his_on_alert()

    def action_cancel(self):
        reviews = (
            self.env["his.hr.contract.review"]
            .sudo()
            .search([("deadline_id", "in", self.ids), ("state", "in", ("sent", "evaluated"))])
        )
        res = super().action_cancel()
        reviews.activity_ids.unlink()
        reviews.write({"state": "cancelled"})
        return res

    def _his_on_reminder(self):
        review = self._his_review() if self.kind in CONTRACT_KINDS else False
        if review:
            # W2-05 Δ4 : la relance de J-15 va a la responsable qui evalue.
            user = review.manager_user_id
            return self._his_schedule(user, user._his_lang_env()._("Reminder: evaluate %s", self.employee_id.name))
        return super()._his_on_reminder()
