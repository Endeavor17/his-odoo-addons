from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

FA = "his_hr_academic.group_acad_hr"
# What Faculty Affairs may change on a teacher piece themselves (a paper piece brought in, a
# rejection); accepting goes through action_accept, which checks the file.
FA_FIELDS = {"file", "file_name"}


class HisHrDocumentType(models.Model):
    _inherit = "his.hr.document.type"

    his_academic = fields.Boolean(
        string="Teacher Piece", help="Asked of vacataire teachers and checked by Faculty Affairs."
    )
    his_acad_yearly = fields.Boolean(
        string="Renewed Each Academic Year",
        help="Counts only when accepted from 1 June of the contract's academic year (e.g. the home-university "
        "authorisation, signed for one year).",
    )


class HisHrDocument(models.Model):
    _inherit = "his.hr.document"

    def _his_current_pieces(self):
        """The teacher's file as shown: per type, the pieces still to send or check, else the latest
        accepted one (last year's authorisation is not shown next to this year's request)."""
        current = self.browse()
        for doc_type in self.type_id:
            docs = self.filtered(lambda d, t=doc_type: d.type_id == t)
            # A type no longer asked (archived, e.g. the CV) shows its accepted paper only.
            pending = docs.filtered(lambda d: d.state != "accepted" and d.type_id.active)
            accepted = docs.filtered(lambda d: d.state == "accepted")
            current |= (
                pending or accepted.sorted(lambda d: (d.checked_on or fields.Date.to_date("1900-01-01"), d.id))[-1:]
            )
        return current

    def _his_faculty_affairs_only(self):
        user = self.env.user
        return (
            not self.env.su
            and user.has_group(FA)
            and not user.has_group("hr.group_hr_user")
            and not user.has_group("his_hr_dossier.group_hr_admin")
        )

    def action_accept(self):
        # Faculty Affairs check the teacher pieces (R5-11); HR Administration keeps the others.
        if self._his_faculty_affairs_only():
            if self.filtered(lambda d: not d.type_id.his_academic):
                raise AccessError(_("Faculty Affairs check the teacher pieces only."))
            self.check_access("write")
            if self.filtered(lambda d: not d.file):
                raise UserError(_("A piece is accepted once its file is there."))
            return super(HisHrDocument, self.sudo()).action_accept()
        return super().action_accept()

    def action_reject(self, reason=None):
        # Same path as accepting: Faculty Affairs reject teacher pieces through the button only.
        if self._his_faculty_affairs_only():
            if self.filtered(lambda d: not d.type_id.his_academic):
                raise AccessError(_("Faculty Affairs check the teacher pieces only."))
            self.check_access("write")
            return super(HisHrDocument, self.sudo()).action_reject(reason)
        return super().action_reject(reason)

    def write(self, vals):
        if self._his_faculty_affairs_only():
            if set(vals) - FA_FIELDS:
                raise AccessError(_("Faculty Affairs check the teacher pieces only."))
            if "file" in vals:
                vals = {**vals, "state": "uploaded"}  # a new file is checked again
        res = super().write(vals)
        if vals.get("state") in ("rejected", "uploaded", "missing"):
            # A piece sent back or replaced reopens a file that was complete.
            employees = self.sudo().filtered("type_id.his_academic").employee_id
            # Only the files that miss a piece now: this year's request does not reopen last year's.
            self.env["his.acad.contract"].sudo().search(
                [("employee_id", "in", employees.ids), ("state", "=", "complete")]
            ).filtered(lambda c: c._his_missing_pieces()).write({"state": "documents"})
        if vals.get("state") == "accepted":
            teacher = self.sudo().filtered("type_id.his_academic")
            photo = self.env.ref("his_hr_academic.doc_type_acad_photo", raise_if_not_found=False)
            teacher.filtered(lambda d: d.type_id == photo).employee_id._his_badge_request()
            self.env["his.acad.contract"].sudo().search(
                [("employee_id", "in", teacher.employee_id.ids), ("state", "=", "documents")]
            )._his_check_complete()
        return res
