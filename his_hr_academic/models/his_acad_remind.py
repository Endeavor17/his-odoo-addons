from odoo import _, models
from odoo.exceptions import UserError

from .his_acad_need import check_group


class HisAcadRemindMixin(models.AbstractModel):
    """HR, 2026-12-22: a button that mails a teacher who is late, on one record or a selection. The
    automatic reminders (missing pieces, renewal survey) go on beside it."""

    _name = "his.acad.remind.mixin"
    _description = "Teacher Reminder Mixin"

    def _his_remind_ready(self):
        """Is something waited from the teacher of this record?"""
        raise NotImplementedError

    def _his_remind_email(self):
        self.ensure_one()
        return self.person_id.sudo().email

    def _his_remind_send(self):
        raise NotImplementedError

    def action_his_remind(self):
        check_group(self.env, "hr")
        self.check_access("write")
        due = self.filtered(lambda record: record._his_remind_ready() and record._his_remind_email())
        skipped = ", ".join((self - due).mapped(lambda record: record.person_id.sudo().name or record.display_name))
        if not due:
            raise UserError(
                _("No reminder sent: nothing is waited from the teacher, or there is no e-mail address (%s).", skipped)
            )
        for record in due:
            record._his_remind_send()
            self.env["his.acad.step"]._his_log(record, "Reminder sent")
        message = _("Reminders sent: %s.", len(due))
        if skipped:
            message += " " + _("Not sent (nothing waited, or no e-mail address): %s.", skipped)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "warning" if skipped else "success",
                "message": message,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }
