from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin


@tagged("post_install", "-at_install")
class TestFlp(ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()
        cls.semester.his_flp_current = True
        cls.teacher = (
            cls.env["his.person"]
            .sudo()
            .create({"name": "Enseignant Fictif 01", "type_personne": "enseignant", "rang_academique": "MCA"})
        )

    def _row(self, key="C99-001", **changes):
        data = {
            "B": "TST101",
            "C": "Module fictif 01",
            "D": "MI",
            "G": "L1",
            "I": "AR",
            "J": "UEM",
            "K": "1.5",
            "O": "12",
            "W": "Enseignant  Fictif 01",
            "AC": "",
        }
        data.update(changes)
        return {"key": key, "data": data}

    def _submit(self, *rows):
        return self.env["his.acad.import"].with_user(self.users["integration"]).submit("flp", list(rows))

    def _import(self, key="C99-001"):
        return self.env["his.acad.import"].sudo().search([("source", "=", "flp"), ("key", "=", key)])

    def _line(self, key="C99-001"):
        return self.env["his.acad.sheet.line"].sudo().search([("flp_key", "=", key)])

    def test_flp_row_creates_flipped_line_and_contract(self):
        self.assertEqual(self._submit(self._row())["applied"], 1)
        line = self._line()
        self.assertEqual(
            (line.mode, line.hours_lecture, line.weeks, line.flp_course_ids), ("flipped", 1.5, 12, "TST101")
        )
        self.assertEqual(line.sheet_id.person_id, self.teacher)
        self.assertEqual(
            (line.sheet_id.source, line.sheet_id.state, line.sheet_id.semester_id), ("flp", "sent", self.semester)
        )
        self.assertEqual(line.contract_id.kind, "hr05")
        self.assertEqual(line.hourly_rate, 4850)
        self.assertEqual((self._import().res_model, self._import().res_id), ("his.acad.sheet.line", line.id))

    def test_flp_row_twice_one_line_one_contract(self):
        self._submit(self._row())
        self.assertEqual(self._submit(self._row())["unchanged"], 1)
        self._submit(self._row(K="1.5 "))  # same content, other spelling: re-applied, nothing doubled
        self.assertEqual(len(self._line()), 1)
        self.assertEqual(len(self.env["his.acad.contract"].sudo().search([("person_id", "=", self.teacher.id)])), 1)

    def test_two_rows_of_one_teacher_share_the_sheet(self):
        self._submit(self._row(), self._row("C99-002", B="TST102", C="Module fictif 02"))
        first, second = self._line("C99-001"), self._line("C99-002")
        self.assertEqual(first.sheet_id, second.sheet_id)
        self.assertEqual((first.contract_id.kind, second.contract_id.kind), ("hr05", "hr06"))

    def test_unknown_teacher_goes_to_review_then_resolution_reused(self):
        self._submit(self._row(W="أستاذ غير معروف"))
        row = self._import()
        self.assertEqual(row.state, "review")
        self.assertFalse(self._line())
        wizard = (
            self.env["his.acad.resolve.wizard"]
            .with_user(self.users["hr"])
            .create({"import_id": row.id, "person_id": self.teacher.id})
        )
        wizard.action_confirm()
        self.assertEqual(row.state, "applied")
        self.assertEqual(row.resolution, {"person_id": self.teacher.id})
        self.assertEqual(self._line().sheet_id.person_id, self.teacher)
        self._submit(self._row(W="أستاذ غير معروف", K="3"))
        self.assertEqual(row.state, "applied", "the choice is reused for that HIS_ID")

    def test_faculty_affairs_find_the_teacher_in_the_dialog(self):
        found = (
            self.env["his.person"]
            .with_user(self.users["hr"])
            .name_search("Enseignant Fictif", domain=[("type_personne", "=", "enseignant")])
        )
        self.assertIn(self.teacher.id, [pid for pid, _name in found])
        student = self.env["his.person"].sudo().create({"name": "Etudiant Fictif", "type_personne": "etudiant"})
        self.assertFalse(self.env["his.person"].with_user(self.users["hr"]).search([("id", "=", student.id)]))

    def test_only_faculty_affairs_resolve(self):
        self._submit(self._row(W="Personne"))
        for user in (self.users["pedagogy"], self.plain, self.users["integration"]):
            with self.assertRaises(AccessError):
                self.env["his.acad.resolve.wizard"].with_user(user).create(
                    {"import_id": self._import().id, "person_id": self.teacher.id}
                ).action_confirm()

    def test_unknown_module_is_created(self):
        self._submit(self._row(B="NEW301 / NEW302", C="Nouveau module", G="L3", J="UED", L="1.5"))
        module = self.env["his.academic.module"].search([("code", "=", "NEW301")])
        self.assertEqual(
            (module.name, module.faculty_id.code, module.level, module.unit_type, module.language, module.hours_td),
            ("Nouveau module", "MI", "L3", "ued", "ar", 1.5),
        )
        self.assertEqual(self._line().flp_course_ids, "NEW301 / NEW302")
        self._submit(self._row("C99-003", B=" new301 ", C="Autre titre"))
        self.assertEqual(self.env["his.academic.module"].search_count([("code", "ilike", "NEW301")]), 1)

    def test_no_flp_semester_is_an_error(self):
        self.semester.his_flp_current = False
        self._submit(self._row())
        self.assertEqual(self._import().state, "error")
        self.assertIn("Receives FLP Rows", self._import().message)

    def test_one_flp_semester_at_a_time(self):
        other = self.env["his.academic.semester"].create(
            {"academic_year": "2027-2028", "season": "fall", "date_start": "2027-10-01", "date_end": "2028-02-01"}
        )
        other.his_flp_current = True
        self.assertFalse(self.semester.his_flp_current)

    def test_flp_change_after_generation_goes_to_review(self):
        self._submit(self._row())
        line = self._line()
        line.contract_id.sudo().state = "generated"
        self._submit(self._row(K="3"))
        self.assertEqual(self._import().state, "review")
        self.assertEqual(line.hours_lecture, 1.5, "the contract is never changed silently")

    def test_flp_change_before_generation_updates_the_line(self):
        self._submit(self._row())
        self._submit(self._row(K="3"))
        line = self._line()
        self.assertEqual((line.hours_lecture, self._import().state), (3, "applied"))
        self.assertAlmostEqual(line.planned_amount, 4850 * 3 * 12 * 1.3)

    def test_blank_teacher_creates_nothing(self):
        self._submit(self._row(W=""), self._row("C99-004", B=""))
        self.assertFalse(self._line("C99-001") | self._line("C99-004"))
        self.assertEqual(set(self._import("C99-001").mapped("state")), {"applied"})
        self.assertTrue(self._import("C99-001").message)

    def test_sheet_total_gap_is_flagged(self):
        self._submit(self._row(AC="10000"))
        self.assertIn("10000", self._import().message)

    def test_report_plan_keeps_line_pending(self):
        Queue = self.env["his.acad.writeback"]
        line = Queue._his_queue("C02-001", "contract", "عقد التدريس بمنهجية الصف المعكوس")
        count = Queue.with_user(self.users["integration"]).report_plan(
            [{"id": line.id, "cell": "X17", "old": "", "new": line.value}]
        )
        self.assertEqual(count, 1)
        self.assertEqual((line.state, line.plan_cell, line.plan_old, line.plan_new), ("pending", "X17", "", line.value))
        self.assertTrue(line.plan_on)
        self.assertEqual(
            Queue.with_user(self.users["integration"]).pending(),
            [{"id": line.id, "sheet": "flp", "row_key": "C02-001", "column": "contract", "value": line.value}],
        )

    def test_report_plan_refused_without_integration_group(self):
        line = self.env["his.acad.writeback"]._his_queue("C02-001", "contract", "عقد التدريس")
        for user in (self.users["hr"], self.plain):
            with self.assertRaises(AccessError):
                self.env["his.acad.writeback"].with_user(user).report_plan([{"id": line.id, "cell": "X2"}])
