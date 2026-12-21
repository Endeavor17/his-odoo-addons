from odoo import fields, models
from odoo.addons.his_hr_dossier.models.lang import his_lang

from .his_hr_doc_mixin import fsi, ltr, number
from .hr_leave import box, hour_label


class HisHrOvertimeRequest(models.Model):
    """HR's overtime authorisation request (D10), printed for the signatures, any state, not numbered."""

    _name = "his.hr.overtime.request"
    _inherit = ["his.hr.overtime.request", "his.hr.doc.mixin"]

    his_doc_manager = fields.Char(compute="_compute_his_doc_overtime")
    his_doc_tasks = fields.Char(compute="_compute_his_doc_overtime")
    his_doc_day = fields.Char(compute="_compute_his_doc_overtime")
    his_doc_day_kind = fields.Char(compute="_compute_his_doc_overtime")
    his_doc_from = fields.Char(compute="_compute_his_doc_overtime")
    his_doc_to = fields.Char(compute="_compute_his_doc_overtime")
    his_doc_hours = fields.Char(compute="_compute_his_doc_overtime")
    his_doc_accepted_box = fields.Char(compute="_compute_his_doc_overtime")
    his_doc_refused_box = fields.Char(compute="_compute_his_doc_overtime")
    his_doc_refusal = fields.Char(compute="_compute_his_doc_overtime")

    def _compute_his_doc_overtime(self):
        ar = his_lang(self.env, "ar_001")
        for request in self:
            sudo = request.sudo()
            employee = sudo.employee_id
            calendar = employee.resource_calendar_id or employee.company_id.resource_calendar_id
            request.his_doc_manager = fsi(employee.parent_id.name or sudo.requested_by_id.name)
            reason = sudo.reason_id.with_context(lang=ar).name
            request.his_doc_tasks = " - ".join(fsi(text) for text in (reason, sudo.reason) if text)
            request.his_doc_day = ltr(self._his_doc_day(sudo.date))
            works = not calendar or not sudo.date or calendar._works_on_date(sudo.date)
            request.his_doc_day_kind = "عادي" if works else "راحة"
            request.his_doc_from = ltr(hour_label(sudo.time_start))
            request.his_doc_to = ltr(hour_label((sudo.time_start or 0.0) + (sudo.hours or 0.0)))
            request.his_doc_hours = ltr(number(sudo.hours))
            request.his_doc_accepted_box = box(sudo.state == "approved")
            request.his_doc_refused_box = box(sudo.state == "refused")
            request.his_doc_refusal = fsi(sudo.refusal_reason) if sudo.state == "refused" else ""

    def action_his_print_form(self):
        self.ensure_one()
        return self.env.ref("his_hr_documents.report_overtime_request").report_action(self, config=False)
