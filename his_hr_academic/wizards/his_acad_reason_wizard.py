from odoo import _, fields, models
from odoo.exceptions import UserError


class HisAcadReasonWizard(models.TransientModel):
    """Asks the reason of a rejection, refusal, correction or hold, then calls the
    record's method with it. Only the methods the target model lists are callable."""

    _name = "his.acad.reason.wizard"
    _description = "Reason for the Decision"

    res_model = fields.Char(required=True)
    res_ids = fields.Json(required=True)
    method = fields.Char(required=True)
    reason = fields.Text(required=True)

    def action_confirm(self):
        self.ensure_one()
        records = self.env[self.res_model].browse(self.res_ids or [])
        if self.method not in getattr(records, "_his_reason_methods", ()):
            raise UserError(_("This decision cannot be given from this window."))
        getattr(records, self.method)(reason=self.reason)
        return {"type": "ir.actions.act_window_close"}
