from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin

TAB = "FALL 26 I COURSES TRACKING"


@tagged("post_install", "-at_install")
class TestAttendance(ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()
        cls.semester.his_acad_attendance_tab = TAB
        cls.semester.his_flp_current = True

    def _row(self, key="r1", **changes):
        data = {
            "tab": TAB,
            "A": "Classroom",
            "B": "L1-MI-G1-FR",
            "C": "Need module A",
            "D": "Enseignant  Test",
            "DW": "71%",
            "DY": "1",
        }
        data.update(changes)
        return {"key": key, "data": data}

    def _submit(self, *rows):
        return (
            self.env["his.acad.import"].with_user(self.users["integration"]).submit("registrar_attendance", list(rows))
        )

    def _import(self, key="r1"):
        return self.env["his.acad.import"].sudo().search([("source", "=", "registrar_attendance"), ("key", "=", key)])

    def _classroom_line(self):
        person = self._person()
        sheet = self._sheet(person)
        self._make(sheet)
        return sheet.line_ids

    def test_attendance_lands_on_the_matching_line(self):
        line = self._classroom_line()
        self.assertEqual(self._submit(self._row())["applied"], 1)
        self.assertAlmostEqual(line.att_progress, 0.71)
        self.assertEqual((line.att_absences, line.att_import_id), (1, self._import()))

    def test_attendance_skips_replaced_and_pending_lines(self):
        """Final review I1: after a Replaces, the Registrar's row lands on the new line."""
        old = self._classroom_line()
        old.sudo().write({"drop_state": "replaced"})
        new_sheet = self._sheet(old.sheet_id.person_id)
        self._make(new_sheet)
        pending = self._sheet(old.sheet_id.person_id)
        pending.sudo().state = "sent"
        self.assertEqual(self._submit(self._row())["applied"], 1)
        self.assertEqual(new_sheet.line_ids.att_import_id, self._import())
        self.assertFalse(old.att_import_id)
        self.assertFalse(pending.line_ids.att_import_id)

    def test_module_code_also_matches(self):
        line = self._classroom_line()
        self._submit(self._row(C="nda10n"))
        self.assertEqual(line.att_import_id, self._import())

    def test_attendance_twice_one_record(self):
        line = self._classroom_line()
        self._submit(self._row())
        self.assertEqual(self._submit(self._row())["unchanged"], 1)
        self._submit(self._row(DW="80%"))
        self.assertEqual(len(self._import()), 1)
        self.assertAlmostEqual(line.att_progress, 0.8)

    def test_flipped_row_feeds_annex_02_line(self):
        teacher = self._person("Enseignant Flipped")
        flp = {
            "B": "FLP10N",
            "C": "Flipped module",
            "D": "MI",
            "G": "L1",
            "I": "AR",
            "J": "UEM",
            "K": "1.5",
            "O": "12",
            "W": "Enseignant Flipped",
            "AC": "",
            "AR": "6",
        }
        self.env["his.acad.import"].with_user(self.users["integration"]).submit(
            "flp", [{"key": "C99-050", "data": flp}]
        )
        lines = self.env["his.acad.sheet.line"].sudo().search([("flp_key", "=", "C99-050")])
        self._submit(self._row(A="Flipped", C="Flipped module", D="Enseignant Flipped", DW="100%", DY="0"))
        annex02 = lines.filtered(lambda l: l.flp_annex == "02")
        self.assertEqual((annex02.att_progress, annex02.att_import_id), (1.0, self._import()))
        self.assertFalse(lines.filtered(lambda l: l.flp_annex == "01").att_import_id)
        self.assertEqual(annex02.sheet_id.person_id, teacher)

    def test_digital_row_changes_nothing(self):
        line = self._classroom_line()
        self._submit(self._row(A="Digital"))
        self.assertEqual(self._import().state, "applied")
        self.assertTrue(self._import().message)
        self.assertFalse(line.att_import_id)

    def test_unknown_tab_is_an_error(self):
        self._classroom_line()
        self._submit(self._row(tab="SPRING 99 I COURSES TRACKING"))
        self.assertEqual(self._import().state, "error")
        self.assertIn("Registrar Attendance Tab", self._import().message)

    def test_no_line_goes_to_review(self):
        self._classroom_line()
        self._submit(self._row(C="Module inconnu"))
        self.assertEqual(self._import().state, "review")
        self.assertFalse(self._import().his_needs_person)

    def test_officer_does_not_name_themselves_on_a_row(self):
        officer = self.users["hr"]
        line = self._classroom_line()
        employee = self.env["hr.employee"].sudo().create({"name": "Officer who teaches"})
        employee.user_id = officer
        employee.person_id = line.sheet_id.person_id
        self._submit(self._row(D="Somebody Else"))
        row = self._import()
        vals = {"import_id": row.id, "person_id": line.sheet_id.person_id.id}
        Wizard = self.env["his.acad.resolve.wizard"]
        with self.assertRaisesRegex(UserError, "name yourself"), self.cr.savepoint():
            Wizard.with_user(officer).create(vals).action_confirm()
        self.assertFalse(line.sudo().att_import_id)
        colleague = officer.copy({"login": "fa.colleague@his.test"})
        Wizard.with_user(colleague).create(vals).action_confirm()
        self.assertEqual(line.sudo().att_import_id, row)

    def test_unknown_teacher_review_and_choice_reused(self):
        line = self._classroom_line()
        self._submit(self._row(D="أستاذ غير معروف"))
        row = self._import()
        self.assertEqual((row.state, row.his_needs_person), ("review", True))
        wizard = (
            self.env["his.acad.resolve.wizard"]
            .with_user(self.users["hr"])
            .create({"import_id": row.id, "person_id": line.sheet_id.person_id.id})
        )
        wizard.action_confirm()
        self.assertEqual(row.state, "applied")
        self._submit(self._row(D="أستاذ غير معروف", DW="90%"))
        self.assertAlmostEqual(line.att_progress, 0.9, msg="the choice is kept for that row")

    def test_attendance_odd_values(self):
        line = self._classroom_line()
        self._submit(self._row(DW="120%"))
        self.assertAlmostEqual(line.att_progress, 1.2)
        self._submit(self._row(DW=0.95, DY=2))  # n8n reads UNFORMATTED_VALUE: numbers
        self.assertEqual((line.att_progress, line.att_absences), (0.95, 2))
        for odd in ("", "#DIV/0!"):
            self._submit(self._row(DW=odd))
            self.assertFalse(line.att_import_id, f"{odd!r}: progress unknown, attendance cleared")
            self.assertTrue(self._import().message)

    def _group(self, name):
        return self.env["his.academic.group"].sudo().create({"name": name, "semester_id": self.semester.id})

    def test_group_decides_the_line(self):
        person = self._person()
        sheet = self._sheet(person, modes=("classroom", "classroom"), modules=[self.mod_a, self.mod_a])
        g1, g2 = sheet.line_ids
        g1.sudo().group_id, g2.sudo().group_id = self._group("L1-MI-G1-FR"), self._group("L1-MI-G2-FR")
        self._make(sheet)
        self._submit(self._row(B="L1-MI-G2-FR", DW="90%"))
        self.assertEqual((g2.att_progress, g1.att_import_id), (0.9, g1.att_import_id.browse()))

    def test_two_rows_on_one_line_go_to_review(self):
        line = self._classroom_line()  # no group: both rows match it
        self._submit(self._row("r1", B="L1-MI-G1-FR", DW="71%"), self._row("r2", B="L1-MI-G2-FR", DW="100%"))
        self.assertEqual((self._import("r1").state, self._import("r2").state), ("applied", "review"))
        self.assertFalse(line.att_import_id, "two rows on one line: the pay line shows the attendance as missing")

    def test_several_lines_go_to_review(self):
        person = self._person()
        sheet = self._sheet(person, modes=("classroom", "classroom"), modules=[self.mod_a, self.mod_a])
        self._make(sheet)
        self._submit(self._row())
        self.assertEqual(self._import().state, "review")
        self.assertFalse(sheet.line_ids.att_import_id)

    def test_cancelled_contract_line_not_matched(self):
        line = self._classroom_line()
        line.contract_id.sudo().state = "cancelled"
        self._submit(self._row())
        self.assertEqual(self._import().state, "review")

    def test_bad_values_are_errors(self):
        line = self._classroom_line()
        for key, changes in (
            ("b1", {"DY": "#VALUE!"}),
            ("b2", {"DY": "-1"}),
            ("b3", {"DY": "1.5"}),
            ("b4", {"DW": 71}),
        ):
            self._submit(self._row(key, **changes))
            self.assertEqual(self._import(key).state, "error", changes)
        self.assertFalse(line.att_import_id)

    def test_review_row_is_retried(self):
        self._submit(self._row())
        self.assertEqual(self._import().state, "review")
        line = self._classroom_line()
        self.assertEqual(self._submit(self._row())["applied"], 1, "the same row is tried again once the line exists")
        self.assertEqual(line.att_import_id, self._import())

    def test_unchanged_row_is_seen_again(self):
        self._classroom_line()
        self._submit(self._row())
        self._import().last_seen = "2026-01-01 00:00:00"
        self._submit(self._row())
        self.assertGreater(str(self._import().last_seen), "2026-01-02")
