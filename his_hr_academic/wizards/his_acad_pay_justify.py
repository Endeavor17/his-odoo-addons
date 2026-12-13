from odoo import fields, models


class HisAcadPayJustifyWizard(models.TransientModel):
    """R6-6: Faculty Affairs justify a gap with a reason and, if they say so, another amount."""

    _name = "his.acad.pay.justify.wizard"
    _description = "Justify a Pay Gap"

    line_ids = fields.Many2many("his.acad.pay.line", required=True)
    reason = fields.Text(required=True)
    change_amount = fields.Boolean(string="Change the Amount")
    amount = fields.Float(string="Amount (DA)")

    def action_confirm(self):
        self.ensure_one()
        self.line_ids.action_his_justify(reason=self.reason, amount=self.amount if self.change_amount else None)
        return {"type": "ir.actions.act_window_close"}
