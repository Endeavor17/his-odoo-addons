from odoo import fields, models


class HisHrPayReason(models.TransientModel):
    _name = "his.hr.pay.reason"
    _description = "Reason to Lock or Reopen a Pay Sheet"

    sheet_id = fields.Many2one("his.hr.pay.sheet", required=True)
    mode = fields.Selection([("force", "Lock Anyway"), ("reopen", "Reopen")], required=True)
    issue_ids = fields.One2many(related="sheet_id.issue_ids")
    reason = fields.Text(required=True)

    def action_confirm(self):
        self.ensure_one()
        if self.mode == "force":
            self.sheet_id.action_lock(force_reason=self.reason)
        else:
            self.sheet_id.action_reopen(self.reason)
        return {"type": "ir.actions.act_window_close"}
