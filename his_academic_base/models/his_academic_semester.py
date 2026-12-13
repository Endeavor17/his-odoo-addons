import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

SEASONS = [("fall", "Fall"), ("spring", "Spring")]


class HisAcademicSemester(models.Model):
    _name = "his.academic.semester"
    _description = "Academic Semester"
    _order = "date_start desc"

    name = fields.Char(compute="_compute_name", store=True)
    academic_year = fields.Char(required=True, help="Format YYYY-YYYY, e.g. 2026-2027.")
    season = fields.Selection(SEASONS, required=True)
    date_start = fields.Date(string="Start", required=True)
    date_end = fields.Date(string="End", required=True)
    renewal_deadline = fields.Date(help="Last day for teachers to answer the renewal survey.")
    active = fields.Boolean(default=True)

    _year_season_unique = models.Constraint(
        "UNIQUE(academic_year, season)", "This semester already exists for this academic year."
    )

    @api.depends("academic_year", "season")
    def _compute_name(self):
        # Stored in English whoever creates it (imports look it up); display_name translates.
        for semester in self:
            semester.name = f"{semester.academic_year or ''} {dict(SEASONS).get(semester.season, '')}".strip()

    @api.depends("academic_year", "season")
    @api.depends_context("lang")
    def _compute_display_name(self):
        seasons = dict(self._fields["season"]._description_selection(self.env))
        for semester in self:
            semester.display_name = f"{semester.academic_year or ''} {seasons.get(semester.season, '')}".strip()

    @api.constrains("academic_year", "date_start", "date_end")
    def _check_year_and_dates(self):
        for semester in self:
            match = re.fullmatch(r"(\d{4})-(\d{4})", semester.academic_year or "")
            if not match or int(match[2]) != int(match[1]) + 1:
                raise ValidationError(_("The academic year is written as two following years, e.g. 2026-2027."))
            if semester.date_start >= semester.date_end:
                raise ValidationError(_("A semester ends after it starts."))
