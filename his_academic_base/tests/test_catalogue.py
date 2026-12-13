from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

FACULTY_CODES = ("DSP", "MI", "SHS", "ST", "SEGC", "EDU")


@tagged("post_install", "-at_install")
class TestCatalogue(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Faculty = cls.env["his.faculty"].with_context(active_test=False)
        cls.faculties = {}
        for code in FACULTY_CODES:
            cls.faculties[code] = Faculty.search([("code", "=", code)]) or Faculty.create({"code": code, "name": code})

    def _module(self, faculty_code, code=None):
        return self.env["his.academic.module"].create(
            {
                "code": code or f"T{faculty_code}101",
                "name": f"Test module {faculty_code}",
                "faculty_id": self.faculties[faculty_code].id,
            }
        )

    def _semester(self, year, season, start, end):
        return self.env["his.academic.semester"].create(
            {"academic_year": year, "season": season, "date_start": start, "date_end": end}
        )

    def _teacher(self, **vals):
        return self.env["his.person"].create(
            {"name": "Enseignant Test", "type_personne": "enseignant", "source_system": "manual", **vals}
        )

    def test_rate_domain_follows_faculty(self):
        self.assertEqual(self._module("MI").rate_domain, "info")
        self.assertEqual(self._module("SEGC").rate_domain, "eco")
        for code in ("SHS", "DSP", "EDU"):
            self.assertEqual(self._module(code).rate_domain, "law_edu")
        self.assertEqual(self._module("ST").rate_domain, "sb")

    def test_rate_domain_can_be_overridden(self):
        module = self._module("MI")
        module.rate_domain = "sb"
        self.assertEqual(module.rate_domain, "sb")

    def test_semester_dates_and_unicity(self):
        with self.assertRaises(ValidationError):
            self._semester("2026-2027", "fall", "2027-02-04", "2026-10-17")
        semester = self._semester("2026-2027", "fall", "2026-10-17", "2027-02-04")
        self.assertEqual(semester.name, "2026-2027 Fall")
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            self._semester("2026-2027", "fall", "2026-10-17", "2027-02-04")

    def test_semester_year_format(self):
        for year in ("2026", "2026-2028", "26-27"):
            with self.assertRaises(ValidationError):
                self._semester(year, "spring", "2027-02-15", "2027-06-30")

    def test_module_semester_number_bounds(self):
        with self.assertRaises(ValidationError):
            self.env["his.academic.module"].create(
                {"code": "TBAD", "name": "Bad", "faculty_id": self.faculties["MI"].id, "semester_number": 11}
            )

    def test_group_name_unique_per_semester(self):
        fall = self._semester("2030-2031", "fall", "2030-10-01", "2031-02-01")
        spring = self._semester("2030-2031", "spring", "2031-02-15", "2031-06-30")
        Group = self.env["his.academic.group"]
        Group.create({"name": "L1-MI-G1-FR", "semester_id": fall.id, "level": "L1"})
        Group.create({"name": "L1-MI-G1-FR", "semester_id": spring.id, "level": "L1"})
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            Group.create({"name": "L1-MI-G1-FR", "semester_id": fall.id, "level": "L1"})

    def test_faculty_number_is_nine_digits_and_unique(self):
        teacher = self._teacher()
        with self.assertRaises(ValidationError):
            teacher.his_faculty_number = "2566140"
        with self.assertRaises(ValidationError):
            teacher.his_faculty_number = "25661400A"
        teacher.his_faculty_number = "256614001"
        self._teacher().his_faculty_number = False
        self._teacher().his_faculty_number = False
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            self._teacher(his_faculty_number="256614001")

    def test_new_ranks(self):
        for rank in ("VAC", "PHD", "PRO"):
            self.assertEqual(self._teacher(rang_academique=rank).rang_academique, rank)

    def test_plain_user_reads_but_cannot_write_catalogue(self):
        user = self.env["res.users"].create(
            {"name": "Plain", "login": "plain_acad_test", "group_ids": [(6, 0, [self.env.ref("base.group_user").id])]}
        )
        module = self._module("MI")
        self.env.invalidate_all()
        self.assertEqual(module.with_user(user).name, "Test module MI")
        with self.assertRaises(AccessError):
            module.with_user(user).write({"name": "Changed"})
        with self.assertRaises(AccessError):
            self.env["his.academic.module"].with_user(user).create(
                {"code": "TPLAIN", "name": "No", "faculty_id": self.faculties["MI"].id}
            )
        with self.assertRaises(AccessError):
            module.with_user(user).unlink()

    def test_faculty_change_moves_the_rate_domain(self):
        module = self._module("MI")
        module.rate_domain = "sb"
        module.faculty_id = self.faculties["SEGC"]
        self.assertEqual(module.rate_domain, "eco")
        unknown = self.env["his.faculty"].create({"code": "ZZTEST", "name": "Unknown"})
        module.faculty_id = unknown
        # no silent domain of the old faculty: pay will ask for a domain instead
        self.assertFalse(module.rate_domain)

    def test_too_long_faculty_number_is_refused_not_cut(self):
        teacher = self._teacher()
        with self.assertRaises(ValidationError):
            teacher.his_faculty_number = "2566140012"

    def test_faculty_number_taken_by_archived_person(self):
        archived = self._teacher(his_faculty_number="256614002")
        archived.active = False
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            self._teacher(his_faculty_number="256614002")

    def test_semester_found_by_code_and_shown_translated(self):
        semester = self._semester("2031-2032", "fall", "2031-10-01", "2032-02-01")
        # stored name in one language whoever creates it; the display follows the reader
        self.assertEqual(semester.with_context(lang="fr_FR").name, "2031-2032 Fall")
        semester.invalidate_recordset()
        self.assertEqual(semester.with_context(lang="fr_FR").display_name, "2031-2032 Automne")
        module = self._module("MI", code="TSEARCH42")
        found = self.env["his.academic.module"].name_search("TSEARCH42")
        self.assertIn(module.id, [r[0] for r in found])

    def test_course_unique_per_semester_group_module_mode(self):
        semester = self._semester("2030-2031", "spring", "2031-02-15", "2031-06-30")
        group = self.env["his.academic.group"].create({"name": "L1-MI-G1-FR", "semester_id": semester.id})
        module = self._module("MI", "TCRS101")
        Course = self.env["his.academic.course"]
        vals = {"semester_id": semester.id, "group_id": group.id, "module_id": module.id, "mode": "classroom"}
        course = Course.create(vals)
        self.assertEqual(course.display_name, "L1-MI-G1-FR · TCRS101 · Classroom")
        Course.create({**vals, "mode": "flipped"})
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            Course.create(vals)
        other = self._semester("2031-2032", "fall", "2031-10-01", "2032-02-01")
        with self.assertRaises(ValidationError):
            Course.create({**vals, "semester_id": other.id, "mode": "live"})

    def test_semester_name_follows_the_reading_language(self):
        # A mail in Arabic once showed "Spring": the English name was served from the cache.
        if "fr_FR" not in dict(self.env["res.lang"].get_installed()):
            self.skipTest("French not installed")
        semester = self._semester("2032-2033", "spring", "2033-02-15", "2033-06-30")
        self.assertIn("Spring", semester.with_context(lang="en_US").display_name)
        self.assertIn("Printemps", semester.with_context(lang="fr_FR").display_name)
