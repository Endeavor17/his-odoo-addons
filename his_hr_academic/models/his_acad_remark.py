from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .his_person import TEACHER_TYPES


class HisAcadRemark(models.Model):
    """9.1 (R7-7): a remark on a teacher by QA or Faculty Affairs. Never edited nor deleted
    (no write / unlink right): a correction is a new remark. Programme heads read them at the
    renewal decision."""

    _name = "his.acad.remark"
    _description = "Remark on a Teacher"
    _order = "date desc, id desc"
    _rec_name = "person_id"

    person_id = fields.Many2one(
        "his.person",
        string="Teacher",
        required=True,
        index=True,
        ondelete="restrict",
        domain=[("type_personne", "in", TEACHER_TYPES)],
    )
    # The writers have no read on persons: the search bar searches this copy (final review I1).
    teacher_name = fields.Char(related="person_id.name", store=True, string="Teacher Name")
    semester_id = fields.Many2one("his.academic.semester", string="Semester")
    date = fields.Date(required=True, default=fields.Date.context_today)
    author_id = fields.Many2one(
        "res.users", string="Author", required=True, readonly=True, default=lambda self: self.env.user
    )
    body = fields.Text(string="Remark", required=True)

    @api.depends("person_id", "date")
    def _compute_display_name(self):
        # Names only, in sudo: QA, Faculty Affairs and programme heads have no read on persons.
        for remark in self:
            remark.display_name = f"{remark.person_id.sudo().name or ''} · {remark.date or ''}"

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            # The writer is the author: never a value or a context default (review 7.1 I1).
            for vals in vals_list:
                vals["author_id"] = self.env.uid
        return super().create(vals_list)

    @api.constrains("person_id")
    def _check_teacher(self):
        if self.filtered(lambda r: r.person_id.type_personne not in TEACHER_TYPES):
            raise ValidationError(_("A remark is written on a teacher."))
