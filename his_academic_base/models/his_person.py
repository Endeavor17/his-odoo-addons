import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class HisPerson(models.Model):
    _inherit = "his.person"

    rang_academique = fields.Selection(
        [
            ("PROF", "Professor"),
            ("MCA", "Associate Professor A"),
            ("MCB", "Associate Professor B"),
            ("MAA", "Assistant Lecturer A"),
            ("MAB", "Assistant Lecturer B"),
            ("VAC", "Part-time Lecturer"),
            ("PHD", "PhD Candidate"),
            ("PRO", "Professional"),
        ],
        string="Academic Rank",
        help="Teachers only.",
    )
    specialite = fields.Char(
        string="Specialty",
        help="Declarative free text, as it exists in the HIS referential.",
    )
    his_faculty_number = fields.Char(
        string="Faculty Number",
        size=9,
        copy=False,
        index=True,
        help="Secondary 9-digit teacher number of Faculty Affairs (recruitment year, birth year, "
        "grade, department, serial). The HIS matricule stays the main identifier.",
    )
    faculty_ids = fields.Many2many(
        "his.faculty",
        "his_faculty_person_rel",
        "person_id",
        "faculty_id",
        string="Faculties",
        help="A person may legitimately belong to more than one faculty.",
    )

    @api.constrains("rang_academique", "type_personne")
    def _check_rang_academique(self):
        for person in self:
            if person.rang_academique and person.type_personne != "enseignant":
                raise ValidationError(
                    _(
                        "An academic rank only applies to a teacher. %(person)s is recorded as %(kind)s.",
                        person=person.display_name,
                        kind=dict(self._fields["type_personne"].selection).get(person.type_personne)
                        or _("nothing in particular"),
                    )
                )

    @api.constrains("his_faculty_number")
    def _check_his_faculty_number(self):
        for person in self.filtered("his_faculty_number"):
            if not re.fullmatch(r"[0-9]{9}", person.his_faculty_number):
                raise ValidationError(_("The faculty number has exactly 9 digits."))
            # sudo + archived included: a number hidden from this user is still taken.
            if (
                self.sudo()
                .with_context(active_test=False)
                .search_count(
                    [("his_faculty_number", "=", person.his_faculty_number), ("id", "!=", person.id)], limit=1
                )
            ):
                raise ValidationError(_("Faculty number %(number)s is already used.", number=person.his_faculty_number))
