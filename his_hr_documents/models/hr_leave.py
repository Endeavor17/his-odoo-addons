from datetime import datetime, time, timedelta

import pytz
from odoo import _, api, fields, models
from odoo.addons.his_hr_leave.models.hr_leave import TERMS
from odoo.exceptions import UserError, ValidationError

from .his_hr_doc_mixin import fsi, ltr, number, ref_ar

GROUP_ADMIN = "his_hr_dossier.group_hr_admin"
EXIT_PERMIT = "his_hr_documents.leave_type_exit_permit"
CHECKED_BOX, EMPTY_BOX = "☒", "☐"
# The exit authorisations carry a register number (D7, D8); the exit permit (D3) has no reference line.
NUMBERED_FORMS = ("his_hr_documents.report_leave_exit_annual", "his_hr_documents.report_leave_exit_other")
LEAVE_KINDS = {
    "annual": "his_hr_leave.leave_type_annual",
    "unpaid": "his_hr_leave.leave_type_unpaid",
    "exceptional": "his_hr_leave.leave_type_exceptional",
}


def box(checked):
    return CHECKED_BOX if checked else EMPTY_BOX


def hour_label(value):
    return "%02d:%02d" % divmod(round((value or 0.0) * 60), 60)


class HrLeave(models.Model):
    _name = "hr.leave"
    _inherit = ["hr.leave", "his.hr.doc.mixin"]

    # Business Mission (system only) never appears in the type choice (spec 9.7).
    holiday_status_id = fields.Many2one(
        domain="[('his_system_only', '=', False), '|', ('requires_allocation', '=', False), "
        "('has_valid_allocation', '=', True)]"
    )
    his_late_reason = fields.Char(
        string="Recorded After the Exit Because",
        copy=False,
        help="Exit permit recorded by HR Administration after the exit (emergency): why. Logged in the history.",
    )
    his_is_exit_permit = fields.Boolean(compute="_compute_his_is_exit_permit")
    his_doc_ref = fields.Char(string="Reference", readonly=True, copy=False, help="Register number of the form.")
    his_doc_decided_on = fields.Date(string="Form Dated", readonly=True, copy=False)
    his_doc_request_report_id = fields.Many2one(related="holiday_status_id.his_doc_request_report_id")
    # D3 (exit / absence permit) fields.
    # The private description and phone keep the groups of their source fields (the print reads as the system).
    his_doc_reason = fields.Char(compute="_compute_his_doc_leave", groups="hr_holidays.group_hr_holidays_responsible")
    his_doc_date = fields.Char(compute="_compute_his_doc_leave")
    his_doc_exit_time = fields.Char(compute="_compute_his_doc_leave")
    his_doc_return = fields.Char(compute="_compute_his_doc_leave")
    his_doc_manager = fields.Char(compute="_compute_his_doc_leave")
    his_doc_accepted_box = fields.Char(compute="_compute_his_doc_leave")
    his_doc_refused_box = fields.Char(compute="_compute_his_doc_leave")
    # D1, D2, D7, D8 fields.
    his_doc_ref_ar = fields.Char(compute="_compute_his_doc_forms")
    his_doc_annual_box = fields.Char(compute="_compute_his_doc_forms")
    his_doc_unpaid_box = fields.Char(compute="_compute_his_doc_forms")
    his_doc_exceptional_box = fields.Char(compute="_compute_his_doc_forms")
    his_doc_year = fields.Char(compute="_compute_his_doc_forms")
    his_doc_days = fields.Char(compute="_compute_his_doc_forms")
    his_doc_end = fields.Char(compute="_compute_his_doc_forms")
    his_doc_resume = fields.Char(compute="_compute_his_doc_forms")
    his_doc_decided = fields.Char(compute="_compute_his_doc_forms")
    his_doc_phone = fields.Char(compute="_compute_his_doc_forms", groups="hr.group_hr_user")
    his_doc_balance = fields.Char(compute="_compute_his_doc_forms")
    his_doc_taken = fields.Char(compute="_compute_his_doc_forms")
    his_doc_left = fields.Char(compute="_compute_his_doc_forms")

    @api.depends("holiday_status_id")
    def _compute_his_is_exit_permit(self):
        exit_type = self.env.ref(EXIT_PERMIT, raise_if_not_found=False)
        for leave in self:
            leave.his_is_exit_permit = bool(exit_type) and leave.holiday_status_id == exit_type

    def _compute_his_doc_leave(self):
        for leave in self:
            sudo = leave.sudo()
            employee = sudo.employee_id
            hours = sudo.request_unit_hours
            leave.his_doc_reason = fsi(sudo.private_name)
            leave.his_doc_date = ltr(self._his_doc_day(sudo.request_date_from))
            leave.his_doc_exit_time = ltr(hour_label(sudo.request_hour_from)) if hours else ""
            back = self._his_doc_day(sudo.request_date_to)
            leave.his_doc_return = ltr(f"{back} {hour_label(sudo.request_hour_to)}" if hours else back)
            leave.his_doc_manager = fsi(employee.parent_id.name or employee.leave_manager_id.name)
            leave.his_doc_accepted_box = CHECKED_BOX if sudo.state in ("validate1", "validate") else EMPTY_BOX
            leave.his_doc_refused_box = CHECKED_BOX if sudo.state == "refuse" else EMPTY_BOX

    def _compute_his_doc_forms(self):
        kinds = {key: self.env.ref(xmlid, raise_if_not_found=False) for key, xmlid in LEAVE_KINDS.items()}
        for leave in self:
            sudo = leave.sudo()
            leave_type = sudo.holiday_status_id
            employee = sudo.employee_id
            leave.his_doc_ref_ar = ref_ar(sudo.his_doc_ref)
            leave.his_doc_annual_box = box(leave_type == kinds["annual"])
            leave.his_doc_unpaid_box = box(leave_type == kinds["unpaid"])
            leave.his_doc_exceptional_box = box(leave_type == kinds["exceptional"])
            leave.his_doc_year = ltr(str(sudo.request_date_from.year)) if sudo.request_date_from else ""
            leave.his_doc_days = ltr(number(sudo.number_of_days)) if sudo.number_of_days else ""
            leave.his_doc_end = ltr(self._his_doc_day(sudo.request_date_to))
            if sudo.request_unit_hours and sudo.number_of_days < 1:
                # a few hours: back the same day, at the end of the hours taken (D2 of a recovery in hours)
                resume = f"{self._his_doc_day(sudo.request_date_to)} {hour_label(sudo.request_hour_to)}"
            else:
                resume = self._his_doc_day(sudo._his_doc_resume_day())
            leave.his_doc_resume = ltr(resume)
            leave.his_doc_decided = ltr(self._his_doc_day(sudo.his_doc_decided_on))
            leave.his_doc_phone = ltr(employee.private_phone or employee.mobile_phone or "")
            balance = taken = left = ""
            if leave_type.requires_allocation and employee and sudo.state not in ("refuse", "cancel"):
                # What is left without this request, what it takes, what remains (HR's box of D1).
                data = leave_type.with_context(ignored_leave_ids=sudo.ids).get_allocation_data(
                    employee, sudo.request_date_from
                )[employee]
                available = next((item[1]["virtual_remaining_leaves"] for item in data if item[3] == leave_type.id), 0)
                balance = ltr(number(available))
                taken = ltr(number(sudo.number_of_days))
                left = ltr(number(available - sudo.number_of_days))
            leave.his_doc_balance, leave.his_doc_taken, leave.his_doc_left = balance, taken, left

    def _his_doc_resume_day(self):
        """The first working day after the time off, public holidays skipped (the employee's calendar)."""
        self.ensure_one()
        if not self.request_date_to:
            return False
        if self.request_unit_half and self.request_date_to_period == "am":
            return self.request_date_to  # off in the morning: back that afternoon
        after = self.request_date_to + timedelta(days=1)
        calendar = self.employee_id.resource_calendar_id or self.employee_id.company_id.resource_calendar_id
        if not calendar:
            return after
        start = pytz.timezone(calendar.tz or "Africa/Algiers").localize(datetime.combine(after, time()))
        end = calendar.plan_days(1, start, compute_leaves=True)
        return end.date() if end else after

    # --- Exit permit (P1) and system-only types ------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        leaves = super().create(vals_list)
        if not self.env.su:
            if leaves.filtered("holiday_status_id.his_system_only"):
                raise UserError(_("This time off is created by Odoo from its mission order."))
            leaves._his_check_exit_permit()
            for leave in leaves.filtered(lambda lv: lv.his_is_exit_permit and lv.his_late_reason):
                leave.message_post(
                    body=_(
                        "Recorded after the exit by %(user)s: %(reason)s",
                        user=self.env.user.name,
                        reason=leave.his_late_reason,
                    ),
                    subtype_xmlid="mail.mt_note",
                )
        return leaves

    def write(self, vals):
        to_system_type = self.env["hr.leave.type"].browse(vals.get("holiday_status_id")).his_system_only
        if not self.env.su and (
            to_system_type or ({"state", *TERMS} & vals.keys() and self.filtered("holiday_status_id.his_system_only"))
        ):
            raise UserError(_("This time off follows its mission order: change the mission instead."))
        res = super().write(vals)
        if not self.env.su and TERMS & vals.keys():
            self.filtered(lambda lv: lv.state == "confirm")._his_check_exit_permit()
        return res

    def _his_check_exit_permit(self):
        """Spec P1: a reason, and filed before the exit; after it, only HR Administration records it, with why."""
        now = fields.Datetime.now()
        for leave in self.filtered("his_is_exit_permit"):
            if not leave.sudo().private_name:
                raise ValidationError(_("Write the reason of the exit."))
            if leave.date_from and leave.date_from < now:
                if not self.env.user.has_group(GROUP_ADMIN):
                    raise ValidationError(
                        _("An exit permit is filed before the exit. After it, HR Administration records it.")
                    )
                if not leave.his_late_reason:
                    raise ValidationError(_("Write why this exit permit is recorded after the exit."))

    def _check_approval_update(self, state, raise_if_not_possible=True):
        if not self.env.su and self.filtered("holiday_status_id.his_system_only"):
            if raise_if_not_possible:
                raise UserError(_("This time off follows its mission order: change the mission instead."))
            return False
        return super()._check_approval_update(state, raise_if_not_possible)

    # --- Form printed at validation (spec 9.9) --------------------------------

    def _action_validate(self, check_state=True):
        res = super()._action_validate(check_state=check_state)
        # The types his_hr_leave gives no certificate (hours: the exit permit D3) print their form here; the
        # others print theirs as their leave certificate (D7, D8).
        self.filtered(
            lambda lv: (
                lv.employee_id
                and lv.state == "validate"
                and lv.holiday_status_id.his_doc_report_id
                and (lv.holiday_status_id.request_unit == "hour" or lv.holiday_status_id.his_certificate)
            )
        )._his_doc_print_form()
        return res

    def _his_certificate_report(self):
        return self.holiday_status_id.his_doc_report_id or super()._his_certificate_report()

    def _his_generate_certificate(self):
        """Never for a mission (spec 9.7). The exit authorisations take their register number on the decision
        day, once: a re-validation reprints the same number."""
        leaves = self.filtered(lambda lv: not lv.holiday_status_id.his_system_only)
        numbered = [self.env.ref(xmlid, raise_if_not_found=False) for xmlid in NUMBERED_FORMS]
        today = fields.Date.context_today(self)
        for leave in leaves.sudo().filtered(
            lambda lv: not lv.his_doc_ref and lv.holiday_status_id.his_doc_report_id in numbered
        ):
            leave.write({"his_doc_ref": leave._his_doc_take_ref(today, required=False), "his_doc_decided_on": today})
        return super(HrLeave, leaves)._his_generate_certificate()

    def action_his_print_form(self):
        """HR's paper form of the request (D1, D2), for the signatures; any state, no number."""
        self.ensure_one()
        report = self.sudo().holiday_status_id.his_doc_request_report_id
        if not report:
            raise UserError(_("This kind of time off has no paper form."))
        return report.report_action(self, config=False)

    def _his_doc_print_form(self):
        """The type's form, as the system, filed in the employee's file (same document on a re-validation);
        the employee and HR Administration are notified with it. D3 carries no register number."""
        default_type = self.env.ref("his_hr_leave.doc_type_leave_certificate")
        for leave in self.sudo():
            leave_type = leave.holiday_status_id
            employee = leave.employee_id
            name = f"{leave_type.name} - {employee.name} - {leave.request_date_from}"
            doc = leave._his_doc_store(
                leave_type.his_doc_report_id,
                leave_type.his_doc_type_id or default_type,
                name,
                document=leave.his_certificate_document_id,
            )
            doc.leave_id = leave
            leave.his_certificate_document_id = doc
            hr_admin = (employee.company_id or self.env.company)._his_hr_user("admin")
            leave._his_doc_notify(
                _("%s validated: the form is filed in the employee's file.", leave_type.name),
                employee.user_id.partner_id | hr_admin.partner_id,
                doc,
            )
