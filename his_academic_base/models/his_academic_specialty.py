from odoo import fields, models


class HisAcademicSpecialty(models.Model):
    _name = "his.academic.specialty"
    _description = "Academic Specialty"
    _order = "code"
    _rec_names_search = ["code", "name"]

    code = fields.Char(required=True, index=True)
    name = fields.Char(required=True)
    faculty_id = fields.Many2one("his.faculty", string="Faculty", required=True, ondelete="restrict")
    parent_id = fields.Many2one("his.academic.specialty", string="Parent Track", ondelete="restrict")
    active = fields.Boolean(default=True)

    _code_unique = models.Constraint("UNIQUE(code)", "This specialty code already exists.")

    def _compute_display_name(self):
        for specialty in self:
            specialty.display_name = f"{specialty.code} — {specialty.name}"
