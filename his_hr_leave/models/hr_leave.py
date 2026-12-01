import base64
import logging
from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)


class HrLeave(models.Model):
    _inherit = "hr.leave"

    his_certificate_document_id = fields.Many2one(
        "his.hr.document", string="Leave Certificate", readonly=True, copy=False, groups="hr.group_hr_user"
    )
    his_reminded = fields.Boolean(readonly=True, copy=False)
    his_escalated = fields.Boolean(readonly=True, copy=False)

    @api.model
    def _his_param(self, key, default):
        return int(self.env["ir.config_parameter"].sudo().get_param("his_hr.%s" % key, default) or default)

    # --- Jours calendaires (Loi 90-11 art. 41) --------------------------------

    def _get_durations(self, check_leave_type=True, resource_calendar=None):
        result = super()._get_durations(check_leave_type=check_leave_type, resource_calendar=resource_calendar)
        for leave in self:
            leave_type = leave.holiday_status_id
            if (
                not leave_type.his_calendar_days
                or leave_type.request_unit == "hour"
                or leave.request_unit_hours
                or not (leave.request_date_from and leave.request_date_to)
            ):
                continue
            first, last = leave.request_date_from, leave.request_date_to
            days = {first + timedelta(days=i) for i in range((last - first).days + 1)}
            if not leave_type.include_public_holidays_in_duration:
                days -= leave._his_public_holidays(first, last)
            count = len(days)
            # Demi-journees comme le natif : debut l'apres-midi, fin le matin.
            if leave.request_unit_half:
                count -= 0.5 * (leave.request_date_from_period == "pm") + 0.5 * (leave.request_date_to_period == "am")
            result[leave.id] = (max(0, count), result.get(leave.id, (0, 0))[1])
        return result

    def _his_public_holidays(self, first, last):
        """Les jours feries de la societe entre deux dates. Un jour est ferie
        si le ferie couvre son midi local : robuste au decalage UTC."""
        self.ensure_one()
        tz = pytz.timezone(self.employee_id.tz or self.env.user.tz or "Africa/Algiers")
        holidays = (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search(
                [
                    ("resource_id", "=", False),
                    ("company_id", "in", [False, self.company_id.id or self.env.company.id]),
                    ("date_from", "<=", datetime.combine(last + timedelta(days=1), time.min)),
                    ("date_to", ">=", datetime.combine(first - timedelta(days=1), time.min)),
                ]
            )
        )
        found = set()
        day = first
        while day <= last:
            noon = tz.localize(datetime.combine(day, time(12))).astimezone(pytz.utc).replace(tzinfo=None)
            if any(h.date_from <= noon <= h.date_to for h in holidays):
                found.add(day)
            day += timedelta(days=1)
        return found

    # --- Approbation ----------------------------------------------------------

    def _get_responsible_for_approval(self):
        responsible = super()._get_responsible_for_approval()
        hr_step = self.validation_type == "hr" or (self.validation_type == "both" and self.state == "validate1")
        if not responsible and hr_step:
            # Une etape RH a toujours un destinataire : le titulaire Administration RH.
            responsible = (self.employee_id.company_id or self.env.company)._his_hr_user("admin")
        return responsible

    def action_refuse(self):
        # Tout refus a un motif (W2-01) : sans motif, on ouvre l'assistant.
        reason = self.env.context.get("his_refuse_reason")
        if not reason and not self.env.su:
            return {
                "type": "ir.actions.act_window",
                "name": _("Refuse Time Off"),
                "res_model": "his.hr.leave.refuse.wizard",
                "view_mode": "form",
                "target": "new",
                "context": {"default_leave_ids": [(6, 0, self.ids)]},
            }
        res = super().action_refuse()
        if reason:
            for leave in self.sudo():
                partners = leave.employee_id.user_id.partner_id
                leave.message_post(
                    body=_("Refused: %s", reason),
                    partner_ids=partners.ids,
                    author_id=self.env.user.partner_id.id,
                )
        return res

    @api.model
    def _cron_his_approval_deadline(self):
        """Relance l'approbateur apres le delai, puis escalade a l'Administration RH."""
        hours = self._his_param("leave_approval_hours", 48)
        escalation = self._his_param("leave_escalation_hours", 48)
        now = fields.Datetime.now()
        waiting = self.sudo().search(
            [
                ("state", "in", ("confirm", "validate1")),
                ("create_date", "<=", now - timedelta(hours=hours)),
                ("his_escalated", "=", False),
            ]
        )
        for leave in waiting:
            name = leave.employee_id.name
            if not leave.his_reminded:
                for user in leave._get_responsible_for_approval():
                    leave.activity_schedule(
                        "mail.mail_activity_data_todo",
                        summary=user._his_lang_env()._("Reminder: approve the time off of %s", name),
                        user_id=user.id,
                    )
                leave.his_reminded = True
            elif leave.create_date <= now - timedelta(hours=hours + escalation):
                admin = (leave.employee_id.company_id or self.env.company)._his_hr_user("admin")
                leave.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=admin._his_lang_env()._("Escalation: time off of %s waiting for approval", name),
                    user_id=admin.id,
                )
                leave.his_escalated = True

    # --- Titre de conge (W2-01 Δ6) -------------------------------------------

    def _action_validate(self, check_state=True):
        res = super()._action_validate(check_state=check_state)
        self.filtered("employee_id")._his_generate_certificate()
        return res

    def _his_generate_certificate(self):
        doc_type = self.env.ref("his_hr_leave.doc_type_leave_certificate")
        template = self.env.ref("his_hr_leave.mail_template_leave_certificate")
        Report = self.env["ir.actions.report"].sudo()
        for leave in self.sudo():
            pdf, _type = Report._render_qweb_pdf("his_hr_leave.action_report_leave_certificate", leave.ids)
            name = "%s - %s.pdf" % (_("Leave certificate"), leave.employee_id.name)
            vals = {"file": base64.b64encode(pdf), "file_name": name, "state": "accepted"}
            doc = leave.his_certificate_document_id
            if doc:
                doc.write(vals)
            else:
                doc = self.env["his.hr.document"].sudo().create(
                    dict(vals, employee_id=leave.employee_id.id, type_id=doc_type.id, leave_id=leave.id)
                )
                leave.his_certificate_document_id = doc
            attachment = self.env["ir.attachment"].sudo().create(
                {"name": name, "datas": base64.b64encode(pdf), "res_model": "his.hr.document", "res_id": doc.id}
            )
            template.sudo().send_mail(leave.id, email_values={"attachment_ids": [(4, attachment.id)]})
