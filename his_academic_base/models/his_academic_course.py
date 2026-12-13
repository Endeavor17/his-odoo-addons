from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .his_academic_module import TEACHING_MODES


class HisAcademicCourse(models.Model):
    """R7-3: a module taught to a group in a semester, in one mode (the semester's offer, from the
    Faculty Affairs "Teachers Final Affiliation" tab). Unassigned courses make the needs (10.2)."""

    _name = "his.academic.course"
    _description = "Course Offered"
    _order = "semester_id, group_id, module_id"

    semester_id = fields.Many2one(
        "his.academic.semester", string="Semester", required=True, ondelete="restrict", index=True
    )
    group_id = fields.Many2one("his.academic.group", string="Student Group", required=True, ondelete="restrict")
    module_id = fields.Many2one("his.academic.module", string="Module", required=True, ondelete="restrict", index=True)
    faculty_id = fields.Many2one(related="module_id.faculty_id", store=True, string="Department")
    mode = fields.Selection(TEACHING_MODES, required=True, default="classroom")
    hours_lecture = fields.Float(string="Weekly Lecture Hours")
    hours_td = fields.Float(string="Weekly TD Hours")
    hours_tp = fields.Float(string="Weekly TP Hours")
    hours_total = fields.Float(string="Semester Hours")
    active = fields.Boolean(default=True)

    _offer_unique = models.Constraint(
        "UNIQUE(semester_id, group_id, module_id, mode)", "This course is already offered to this group."
    )

    @api.constrains("semester_id", "group_id")
    def _check_group_semester(self):
        if self.filtered(lambda c: c.group_id.semester_id != c.semester_id):
            raise ValidationError(_("A course is offered to a group of the same semester."))

    @api.depends("group_id.name", "module_id.code", "mode")
    def _compute_display_name(self):
        modes = dict(self._fields["mode"]._description_selection(self.env))
        for course in self:
            course.display_name = f"{course.group_id.name} · {course.module_id.code} · {modes.get(course.mode, '')}"
