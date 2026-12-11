from odoo import fields, models

from .his_academic_module import LANGUAGES, LEVELS


class HisAcademicGroup(models.Model):
    _name = "his.academic.group"
    _description = "Student Group"
    _order = "semester_id, name"  # semester_id follows the semester order: newest first

    name = fields.Char(required=True, help="As written by the Registrar, e.g. L1-MI-G1-FR.")
    level = fields.Selection(LEVELS)
    faculty_id = fields.Many2one("his.faculty", string="Faculty", ondelete="restrict")
    specialty_id = fields.Many2one("his.academic.specialty", string="Specialty", ondelete="restrict")
    language = fields.Selection(LANGUAGES)
    semester_id = fields.Many2one("his.academic.semester", string="Semester", required=True, ondelete="restrict")

    _name_semester_unique = models.Constraint(
        "UNIQUE(name, semester_id)", "This group already exists in this semester."
    )
