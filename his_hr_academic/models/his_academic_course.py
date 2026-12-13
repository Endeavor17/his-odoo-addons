from odoo import api, fields, models


class HisAcademicCourse(models.Model):
    _inherit = "his.academic.course"

    his_acad_covered = fields.Boolean(
        string="Assigned",
        compute="_compute_his_acad_covered",
        search="_search_his_acad_covered",
        help="A teaching line of the semester (not cancelled) covers this module, mode and group.",
    )

    def _his_covering_lines(self):
        return (
            self.env["his.acad.sheet.line"]
            .sudo()
            .search(
                [
                    ("sheet_id.semester_id", "in", self.semester_id.ids),
                    ("module_id", "in", self.module_id.ids),
                    "|",
                    ("contract_id", "=", False),
                    ("contract_id.state", "!=", "cancelled"),
                ]
            )
        )

    def _his_covered_by(self, lines):
        return lines.filtered(
            lambda line: (
                line.sheet_id.semester_id == self.semester_id
                and line.module_id == self.module_id
                and line.mode == self.mode
                and (not line.group_id or line.group_id == self.group_id)
            )
        )

    @api.depends("semester_id", "module_id", "group_id", "mode")
    def _compute_his_acad_covered(self):
        lines = self._his_covering_lines()
        for course in self:
            course.his_acad_covered = bool(course._his_covered_by(lines))

    def _search_his_acad_covered(self, operator, value):
        if operator not in ("=", "!="):
            return NotImplemented
        courses = self.sudo().search([])
        covered = courses.filtered("his_acad_covered")
        wanted = (operator == "=") == bool(value)
        return [("id", "in" if wanted else "not in", covered.ids)]
