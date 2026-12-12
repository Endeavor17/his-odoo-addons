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
        if self.res_model not in self.env or not isinstance(self.res_ids, list):
            raise UserError(_("This decision cannot be given from this window."))
        records = self.env[self.res_model].browse(self.res_ids)
        allowed = getattr(records, "_his_reason_methods", ())
        # A tuple of public method names, never a substring of a string.
        if not isinstance(allowed, (tuple, list, set)) or self.method not in allowed or self.method.startswith("_"):
            raise UserError(_("This decision cannot be given from this window."))
        # A model may decide who gives the reason (a programme head decides on an applicant
        # they can only read); otherwise the person must be able to change the record.
        checker = getattr(records, "_his_reason_check", None)
        if callable(checker):
            checker(self.method)
        else:
            records.check_access("write")
        getattr(records, self.method)(reason=self.reason)
        return {"type": "ir.actions.act_window_close"}
