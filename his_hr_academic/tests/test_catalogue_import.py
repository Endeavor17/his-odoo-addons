from odoo.tests import tagged

from .common import HisAcadCase

TAB = "SPRING27 I Teachers Final Affiliation"


@tagged("post_install", "-at_install")
class TestCatalogueImport(HisAcadCase):
    """W2 (R7-1..R7-3): the Faculty Affairs catalogue tab gives modules, groups and courses."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Faculty = cls.env["his.faculty"].sudo().with_context(active_test=False)
        cls.mi = Faculty.search([("code", "=", "MI")]) or Faculty.create({"code": "MI", "name": "MI"})
        cls.semester = (
            cls.env["his.academic.semester"]
            .sudo()
            .create(
                {
                    "academic_year": "2040-2041",
                    "season": "spring",
                    "date_start": "2041-02-15",
                    "date_end": "2041-06-30",
                    "his_acad_catalogue_tab": TAB,
                }
            )
        )

    def _row(self, key="k1", **changes):
        data = {
            "tab": TAB,
            "A": "New",
            "B": "Spring",
            "C": "MI",
            "D": "L1-MI",
            "E": "L1-MI-G1-FR",
            "F": "Analyse 2",
            "G": "ZZN211N",
            "H": "UEF",
            "I": "3",
            "J": "2",
            "K": "",
            "L": "5",
            "M": "54",
            "N": "Classroom",
            "O": "4",
            "P": "6",
        }
        data.update(changes)
        return {"key": key, "data": data}

    def _submit(self, *rows):
        return (
            self.env["his.acad.import"].with_user(self.users["integration"]).submit("registrar_catalogue", list(rows))
        )

    def _import(self, key="k1"):
        return self.env["his.acad.import"].sudo().search([("source", "=", "registrar_catalogue"), ("key", "=", key)])

    def _courses(self):
        return self.env["his.academic.course"].sudo().search([("semester_id", "=", self.semester.id)])

    def test_catalogue_row_creates_module_group_course(self):
        self.assertEqual(self._submit(self._row())["applied"], 1)
        course = self._courses()
        self.assertEqual(len(course), 1)
        module, group = course.module_id, course.group_id
        self.assertEqual((module.code, module.name, module.faculty_id), ("ZZN211N", "Analyse 2", self.mi))
        self.assertEqual((module.level, module.unit_type, module.weeks), ("L1", "uef", 11))
        self.assertEqual((module.hours_lecture, module.hours_td, module.hours_tp), (3, 2, 0))
        self.assertEqual(
            (group.name, group.semester_id, group.level, group.language), ("L1-MI-G1-FR", self.semester, "L1", "fr")
        )
        self.assertEqual(
            (course.mode, course.hours_lecture, course.hours_td, course.hours_total), ("classroom", 3, 2, 54)
        )
        self.assertEqual((self._import().res_model, self._import().res_id), ("his.academic.course", course.id))

    def test_catalogue_row_twice_one_course(self):
        self._submit(self._row())
        self.assertEqual(self._submit(self._row())["unchanged"], 1)
        self._submit(self._row(M="60"))
        self.assertEqual(len(self._courses()), 1)
        self.assertEqual(self._courses().hours_total, 60)
        self.assertEqual(self.env["his.academic.module"].sudo().search_count([("code", "=", "ZZN211N")]), 1)

    def test_existing_module_is_not_overwritten(self):
        # review 7.2 I1/I2: one module, many rows (one per group): the module is filled, never
        # rewritten; a row that disagrees goes to review, its course is still offered
        module = (
            self.env["his.academic.module"]
            .sudo()
            .create(
                {"code": "ZZN211N", "name": "Analyse 2", "faculty_id": self.mi.id, "weeks": 14, "rate_domain": "sb"}
            )
        )
        self.assertEqual(self._submit(self._row(L=""))["applied"], 1)
        self.assertEqual((module.weeks, module.rate_domain, module.hours_lecture), (14, "sb", 3), "blanks filled only")
        self._submit(self._row("k2", E="L1-MI-G2-FR", F="Analyse II", I="4"))
        self.assertEqual((module.name, module.hours_lecture), ("Analyse 2", 3))
        self.assertEqual(self._import("k2").state, "review")
        self.assertIn("Analyse II", self._import("k2").message)
        self.assertEqual(len(self._courses()), 2)

    def test_several_codes_one_course_each(self):
        self.assertEqual(self._submit(self._row(G="ZZA101 / ZZB102"))["applied"], 1)
        self.assertEqual(sorted(self._courses().module_id.mapped("code")), ["ZZA101", "ZZB102"])

    def test_formula_error_or_text_is_not_a_module(self):
        # review 7.2 I3
        self._submit(self._row("k1", G="#N/A"), self._row("k2", G="MIN211N et MIN212N"))
        self.assertEqual((self._import("k1").state, self._import("k2").state), ("error", "review"))
        self.assertFalse(self._courses())
        self.assertFalse(self.env["his.academic.module"].sudo().search([("code", "in", ("#N", "A", "ET"))]))

    def test_group_found_whatever_the_case(self):
        self._submit(self._row())
        self._submit(self._row("k2", E="l1-mi-g1-fr", N="Flipped"))
        self.assertEqual(len(self._courses().group_id), 1)

    def test_unknown_tab_is_an_error(self):
        self._submit(self._row(tab="SPRING99 I Other"))
        self.assertEqual(self._import().state, "error")
        self.assertIn("Catalogue Tab", self._import().message)

    def test_unknown_department_or_method_is_an_error(self):
        self._submit(self._row("k1", C="XYZ"), self._row("k2", N="Hybrid"))
        self.assertEqual((self._import("k1").state, self._import("k2").state), ("error", "error"))
        self.assertFalse(self._courses())

    def test_archived_module_is_an_error(self):
        self.env["his.academic.module"].sudo().create(
            {"code": "ZZN211N", "name": "Old", "faculty_id": self.mi.id, "active": False}
        )
        self._submit(self._row())
        self.assertEqual(self._import().state, "error")
        self.assertIn("archived", self._import().message)

    def test_blank_code_goes_to_review(self):
        self._submit(self._row("k1", G=""), self._row("k2", E=" "))
        self.assertEqual((self._import("k1").state, self._import("k2").state), ("review", "review"))
        self.assertFalse(self._courses())

    def test_blank_cells_keep_course_hours(self):
        # final review M1 (regraded Important: course hours feed the assigned sheets, then pay)
        self._submit(self._row())
        self._submit(self._row(I="", J="", M="", A="Changed"))
        course = self._courses()
        self.assertEqual((course.hours_lecture, course.hours_td, course.hours_total), (3, 2, 54))
