from odoo import _, api, fields, models
from odoo.addons.his_hr_leave.models.hr_leave import TERMS
from odoo.exceptions import UserError, ValidationError

from .his_hr_doc_mixin import fsi, ltr

GROUP_ADMIN = "his_hr_dossier.group_hr_admin"
EXIT_PERMIT = "his_hr_documents.leave_type_exit_permit"
CHECKED_BOX, EMPTY_BOX = "☒", "☐"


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
    # D3 (exit / absence permit) fields.
    his_doc_reason = fields.Char(compute="_compute_his_doc_leave")
    his_doc_date = fields.Char(compute="_compute_his_doc_leave")
    his_doc_exit_time = fields.Char(compute="_compute_his_doc_leave")
    his_doc_return = fields.Char(compute="_compute_his_doc_leave")
    his_doc_manager = fields.Char(compute="_compute_his_doc_leave")
    his_doc_accepted_box = fields.Char(compute="_compute_his_doc_leave")
    his_doc_refused_box = fields.Char(compute="_compute_his_doc_leave")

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
        self.filtered(
            lambda lv: lv.employee_id and lv.state == "validate" and lv.holiday_status_id.his_doc_report_id
        )._his_doc_print_form()
        return res

    def _his_generate_certificate(self):
        # The leave certificate is for types without their own form, and never for a mission (spec 9.7, 9.9).
        return super(
            HrLeave,
            self.filtered(
                lambda lv: not lv.holiday_status_id.his_doc_report_id and not lv.holiday_status_id.his_system_only
            ),
        )._his_generate_certificate()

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
