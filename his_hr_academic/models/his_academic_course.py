from collections import defaultdict

from odoo import api, fields, models


class HisAcademicCourse(models.Model):
    _inherit = "his.academic.course"

    his_acad_covered = fields.Boolean(
        string="Assigned",
        compute="_compute_his_acad_covered",
        search="_search_his_acad_covered",
        help="A teaching line of the semester (not cancelled) covers this module, mode and group.",
    )

    def _his_covered_ids(self):
        """The ids of these courses that a teaching line covers (review 7.4 I1/I2): a line with a
        group covers that group's course; a line without one covers the course only when it is
        the module's only course of the semester in that mode. One pass, keyed lookups."""
        lines = (
            self.env["his.acad.sheet.line"]
            .sudo()
            .search(
                [
                    ("sheet_id.semester_id", "in", self.semester_id.ids),
                    ("module_id", "in", self.module_id.ids),
                    ("sheet_id.state", "!=", "declined"),
                    ("drop_state", "=", False),
                    "|",
                    ("contract_id", "=", False),
                    ("contract_id.state", "!=", "cancelled"),
                ]
            )
        )
        groups, groupless = defaultdict(set), set()
        for line in lines:
            key = (line.sheet_id.semester_id.id, line.module_id.id, line.mode)
            if line.group_id:
                groups[key].add(line.group_id.id)
            else:
                groupless.add(key)
        offered = defaultdict(int)
        for course in self.sudo().search(
            [("semester_id", "in", self.semester_id.ids), ("module_id", "in", self.module_id.ids)]
        ):
            offered[(course.semester_id.id, course.module_id.id, course.mode)] += 1
        covered = set()
        for course in self:
            key = (course.semester_id.id, course.module_id.id, course.mode)
            if course.group_id.id in groups[key] or (key in groupless and offered[key] == 1):
                covered.add(course.id)
        return covered

    @api.depends("semester_id", "module_id", "group_id", "mode")
    def _compute_his_acad_covered(self):
        covered = self._his_covered_ids()
        for course in self:
            course.his_acad_covered = course.id in covered

    def _search_his_acad_covered(self, operator, value):
        if operator in ("in", "not in"):
            wanted = (True in value) == (operator == "in")
        elif operator in ("=", "!="):
            wanted = bool(value) == (operator == "=")
        else:
            return NotImplemented
        # shortcut: every active course is checked; fine for a few thousand, by semester if it grows
        courses = self.sudo().search([])
        covered = courses._his_covered_ids()
        return [("id", "in" if wanted else "not in", list(covered))]
