from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

LEVELS = [("L1", "L1"), ("L2", "L2"), ("L3", "L3"), ("M1", "M1"), ("M2", "M2")]
LANGUAGES = [("ar", "Arabic"), ("fr", "French"), ("en", "English")]
TEACHING_MODES = [
    ("classroom", "Classroom"),
    ("enhanced", "Enhanced"),
    ("live", "Live"),
    ("flipped", "Flipped"),
    ("digital", "Digital"),
]
# Flipped/Digital pay follows the module's domain (FLP fee grid), not the grade.
RATE_DOMAIN_BY_FACULTY = {"MI": "info", "SEGC": "eco", "SHS": "law_edu", "DSP": "law_edu", "EDU": "law_edu", "ST": "sb"}


class HisAcademicModule(models.Model):
    _name = "his.academic.module"
    _description = "Teaching Module"
    _order = "code"
    _rec_names_search = ["code", "name"]

    code = fields.Char(required=True, index=True, help="Registrar code, e.g. MIN211N.")
    name = fields.Char(string="Title", required=True)
    faculty_id = fields.Many2one("his.faculty", string="Faculty", required=True, ondelete="restrict")
    specialty_id = fields.Many2one("his.academic.specialty", string="Specialty", ondelete="restrict")
    level = fields.Selection(LEVELS)
    semester_number = fields.Integer(help="1 to 10, counted from the first year of the licence.")
    unit_type = fields.Selection(
        [("uef", "UEF"), ("uem", "UEM"), ("ued", "UED"), ("uet", "UET")],
        help="Teaching unit: fundamental, methodology, discovery or transversal.",
    )
    hours_lecture = fields.Float(string="Weekly Lecture Hours")
    hours_td = fields.Float(string="Weekly TD Hours")
    hours_tp = fields.Float(string="Weekly TP Hours")
    weeks = fields.Integer()
    coefficient = fields.Float()
    credits = fields.Float()
    language = fields.Selection(LANGUAGES)
    rate_domain = fields.Selection(
        [("sb", "S.B"), ("info", "INFO"), ("eco", "ECO"), ("law_edu", "LAW-EDU")],
        compute="_compute_rate_domain",
        store=True,
        readonly=False,
        help="Fee domain of the Flipped/Digital grid, taken from the faculty; can be changed.",
    )
    active = fields.Boolean(default=True)

    _code_unique = models.Constraint("UNIQUE(code)", "This module code already exists.")

    @api.depends("faculty_id.code")
    def _compute_rate_domain(self):
        for module in self:
            # Unknown faculty: no domain rather than the old faculty's (pay then asks for it).
            module.rate_domain = RATE_DOMAIN_BY_FACULTY.get(module.faculty_id.code, False)

    @api.constrains("semester_number")
    def _check_semester_number(self):
        for module in self:
            if module.semester_number and not 1 <= module.semester_number <= 10:
                raise ValidationError(_("The semester number goes from 1 to 10."))

    def _compute_display_name(self):
        for module in self:
            module.display_name = f"{module.code} — {module.name}"
