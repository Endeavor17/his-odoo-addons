from odoo import _, fields, models
from odoo.exceptions import AccessError

FA = "his_hr_academic.group_acad_hr"


class HisHrDocumentType(models.Model):
    _inherit = "his.hr.document.type"

    his_academic = fields.Boolean(
        string="Teacher Piece", help="Asked of vacataire teachers and checked by Faculty Affairs."
    )


class HisHrDocument(models.Model):
    _inherit = "his.hr.document"

    def action_accept(self):
        # Faculty Affairs check the teacher pieces (R5-11); HR Administration keeps the others.
        if (
            not self.env.su
            and self.env.user.has_group(FA)
            and not self.env.user.has_group("his_hr_dossier.group_hr_admin")
        ):
            if self.filtered(lambda d: not d.type_id.his_academic):
                raise AccessError(_("Faculty Affairs check the teacher pieces only."))
            self.check_access("write")
            return super(HisHrDocument, self.sudo()).action_accept()
        return super().action_accept()

    def write(self, vals):
        res = super().write(vals)
        if vals.get("state") == "accepted":
            teacher = self.sudo().filtered("type_id.his_academic")
            photo = self.env.ref("his_hr_academic.doc_type_acad_photo", raise_if_not_found=False)
            teacher.filtered(lambda d: d.type_id == photo).employee_id._his_badge_request()
            self.env["his.acad.contract"].sudo().search(
                [("employee_id", "in", teacher.employee_id.ids), ("state", "=", "documents")]
            )._his_check_complete()
        return res
