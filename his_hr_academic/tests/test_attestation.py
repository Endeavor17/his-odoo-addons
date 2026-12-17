from datetime import date

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import freeze_time
from odoo.tools import mute_logger
from odoo.tools.safe_eval import safe_eval, time
from psycopg2 import IntegrityError

from ..models.his_acad_attestation import STATES
from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin
from .test_pay_run import PayMixin

AR_NAME = "أستاذ تجريبي"


class AttestationMixin(PayMixin):
    @classmethod
    def _attestation_setup(cls):
        cls._contract_setup()
        cls.fall = cls.env["his.academic.semester"].create(
            {"academic_year": "2026-2027", "season": "fall", "date_start": "2026-10-17", "date_end": "2027-02-04"}
        )
        # Ended before any run of these tests: the default semester of an attested line.
        cls.last_year = cls.env["his.academic.semester"].create(
            {"academic_year": "2025-2026", "season": "spring", "date_start": "2026-02-15", "date_end": "2026-06-30"}
        )
        cls.spec_mi = cls.env["his.academic.specialty"].create(
            {"code": "TMI", "name": "Maths Info", "faculty_id": cls.mi.id}
        )

    def _group(self, name, level="L1", semester=None, specialty=None):
        semester = semester or self.last_year
        found = self.env["his.academic.group"].search([("name", "=", name), ("semester_id", "=", semester.id)])
        return found or self.env["his.academic.group"].create(
            {
                "name": name,
                "level": level,
                "semester_id": semester.id,
                "specialty_id": (specialty or self.spec_mi).id,
            }
        )

    def _signed(self, person, module=None, semester=None, state="signed", hours=2, group=None):
        """A signed line, by default in a semester that has ended; the teacher has the date of
        birth and the Arabic name an attestation needs to be checked."""
        semester = semester or self.last_year
        sheet = self._sheet(person, modules=[module or self.mod_a], semester=semester)
        sheet.line_ids.sudo().write(
            {"hours_lecture": hours, "group_id": (group or self._group("G-" + person.name, semester=semester)).id}
        )
        for contract in self._make(sheet):
            contract.sudo().state = state
        person.sudo().nom_arabe = person.nom_arabe or AR_NAME
        sheet.line_ids.contract_id.employee_id.sudo().birthday = date(1980, 5, 4)
        return sheet.line_ids

    def _generate(self, person, company=None):
        wizard = (
            self.env["his.acad.attestation.generate"]
            .with_user(self.users["hr"])
            .create({"company_id": (company or self.env.company).id, "person_id": person.id})
        )
        action = wizard.action_generate()
        return self.env["his.acad.attestation"].browse(action["res_id"]).with_user(self.users["hr"])


@tagged("post_install", "-at_install")
class TestAttestation(AttestationMixin, ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._attestation_setup()

    def test_attestation_leaves_out_untaught_modules(self):
        """Spec 2026-12-17: a module dropped untaught is not attested; one dropped after teaching is."""
        person = self._person(name="Dropped Attested")
        untaught = self._signed(person, module=self.mod_a)
        taught = self._signed(person, module=self.mod_b)
        untaught.sudo().write({"drop_state": "dropped", "hours_taught": 0})
        taught.sudo().write({"drop_state": "dropped", "hours_taught": 6})
        attestation = self._generate(person)
        self.assertEqual(attestation.sudo().line_ids.module_id, self.mod_b)

    def test_rows_from_signed_contracts_of_ended_semesters(self):
        person = self._person("Attested Teacher")
        line = self._signed(person)
        self._signed(person, module=self.mod_b, state="created")
        self._signed(person, module=self.mod_eco, semester=self.semester)  # spring 2027: not ended
        other = self.env["res.company"].create({"name": "Other Institute"})
        elsewhere = self._signed(person, module=self.mod_flp)
        elsewhere.contract_id.sudo().company_id = other
        with freeze_time("2026-11-15"):
            attestation = self._generate(person)
        self.assertTrue(attestation.name.startswith("ATT/"))
        self.assertEqual(attestation.state, "generated")
        self.assertEqual(attestation.employee_id, line.contract_id.employee_id)
        row = attestation.line_ids
        self.assertEqual((row.module_id, row.sheet_line_id, row.manual), (self.mod_a, line, False))
        self.assertIn("Attestation generated", attestation.sudo().his_step_ids.mapped("step"))

    def test_same_module_level_specialty_year_prints_once(self):
        person = self._person("Twice Teacher")
        self._signed(person, group=self._group("L1-G1"))
        self._signed(person, group=self._group("L1-G2"))
        self._signed(person, module=self.mod_b, group=self._group("M1-G1", level="M1"))
        attestation = self._generate(person)
        rows = attestation.line_ids.sorted("id")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].level_label, "السنة 1 ليسانس (\u2068Maths Info\u2069)")
        self.assertEqual(rows[1].level_label, "السنة 1 ماستر (\u2068Maths Info\u2069)")
        self.assertEqual(rows[0].module_label, "Need module A")

    def test_line_without_group_uses_the_module_level(self):
        person = self._person("Flp Teacher")
        self.mod_flp.sudo().write({"level": "L2", "specialty_id": self.spec_mi.id})
        content = self._signed(person, module=self.mod_flp)
        annex = self._signed(person, module=self.mod_flp)
        (content | annex).sudo().write({"group_id": False})
        attestation = self._generate(person)
        self.assertEqual(len(attestation.line_ids), 1)
        self.assertEqual(attestation.line_ids.level_label, "السنة 2 ليسانس (\u2068Maths Info\u2069)")

    def test_year_label_is_isolated(self):
        person = self._person("Year Teacher")
        self._signed(person)
        self.assertEqual(self._generate(person).line_ids.year_label, "\u20662025-2026\u2069")

    def test_regenerate_after_semester_end_adds_it(self):
        person = self._person("Later Teacher")
        self._signed(person)
        self._signed(person, module=self.mod_b, semester=self.fall, group=self._group("F-G1", semester=self.fall))
        with freeze_time("2026-11-15"):
            attestation = self._generate(person)
            self.assertEqual(attestation.line_ids.module_id, self.mod_a)
            attestation.write(
                {
                    "line_ids": [
                        (0, 0, {"text_module": "Analyse 1", "text_level": "السنة 1 ليسانس", "text_year": "2019-2020"})
                    ]
                }
            )
        with freeze_time("2027-02-10"):
            attestation.action_regenerate()
        self.assertEqual(attestation.line_ids.filtered(lambda r: not r.manual).module_id, self.mod_a | self.mod_b)
        self.assertEqual(attestation.line_ids.filtered("manual").text_module, "Analyse 1")

    def test_teacher_without_odoo_years_gets_an_empty_attestation(self):
        person = self._person("Old Teacher")
        person.sudo().nom_arabe = AR_NAME
        attestation = self._generate(person)
        self.assertFalse(attestation.line_ids)
        attestation.birth_date = date(1970, 1, 1)
        with self.assertRaisesRegex(UserError, "row"):
            attestation.action_check()
        attestation.write(
            {
                "line_ids": [
                    (0, 0, {"text_module": "Analyse 1", "text_level": "السنة 1 ليسانس", "text_year": "2019-2020"})
                ]
            }
        )
        attestation.action_check()
        self.assertEqual(attestation.state, "checked")

    def test_hand_row_plain_text(self):
        person = self._person("Text Teacher")
        self._signed(person)
        attestation = self._generate(person)
        attestation.write(
            {
                "line_ids": [
                    (0, 0, {"text_module": "Analyse 1", "text_level": "السنة 1 ليسانس", "text_year": "2019-2020"})
                ]
            }
        )
        row = attestation.line_ids.filtered("manual")
        self.assertEqual(
            (row.module_label, row.level_label, row.year_label),
            ("Analyse 1", "السنة 1 ليسانس", "\u20662019-2020\u2069"),
        )
        with self.assertRaises(ValidationError):
            attestation.write({"line_ids": [(0, 0, {"text_level": "السنة 2 ليسانس"})]})
        auto = attestation.line_ids.filtered(lambda r: not r.manual)
        with self.assertRaises(UserError):
            auto.with_user(self.users["hr"]).write({"text_module": "X"})
        with self.assertRaises(UserError):
            auto.with_user(self.users["hr"]).unlink()

    def test_wizard_refuses_a_person_who_is_not_a_teacher(self):
        # I1: the teacher domain is only a view domain; the wizard checks it.
        student = self.env["his.person"].sudo().create({"name": "Student Person", "type_personne": "etudiant"})
        with self.assertRaisesRegex(UserError, "not a teacher"):
            self._generate(student)
        self.assertFalse(self.env["his.acad.attestation"].sudo().search([("person_id", "=", student.id)]))

    def test_hand_rows_print_before_the_odoo_years(self):
        # I2: hand rows are for the years before Odoo.
        person = self._person("Order Teacher")
        self._signed(person)
        attestation = self._generate(person)
        attestation.write(
            {
                "line_ids": [
                    (0, 0, {"text_module": "Analyse 1", "text_level": "السنة 1 ليسانس", "text_year": "2019-2020"})
                ]
            }
        )
        attestation.action_regenerate()  # renders the files, which read the rows in print order
        self.assertEqual(attestation.line_ids.mapped("manual"), [True, False])

    def test_row_needs_a_year_and_check_needs_every_cell(self):
        # I3: a picked module needs a semester or a typed year; Checked refuses a blank level.
        person = self._person("Blank Teacher")
        self._signed(person)
        attestation = self._generate(person)
        with self.assertRaises(ValidationError):
            attestation.write({"line_ids": [(0, 0, {"module_id": self.mod_b.id})]})
        attestation.write({"line_ids": [(0, 0, {"text_module": "Analyse 1", "text_year": "2019-2020"})]})
        with self.assertRaisesRegex(UserError, "level"):
            attestation.action_check()

    def test_generated_row_without_level_names_the_module(self):
        # A module with no level (FLP import) and no group: the message says where to fix it.
        person = self._person("Nolevel Teacher")
        line = self._signed(person, module=self.mod_flp)
        line.sudo().group_id = False
        attestation = self._generate(person)
        with self.assertRaisesRegex(UserError, "Flipped module.*catalogue"):
            attestation.action_check()

    def test_check_needs_birth_date_and_arabic_name(self):
        person = self._person("Check Teacher")
        line = self._signed(person)
        line.contract_id.employee_id.sudo().birthday = False
        attestation = self._generate(person)
        with self.assertRaisesRegex(UserError, "date of birth"):
            attestation.action_check()
        attestation.birth_date = date(1975, 3, 2)
        person.sudo().nom_arabe = False
        with self.assertRaisesRegex(UserError, "Arabic name"):
            attestation.action_check()
        person.sudo().nom_arabe = AR_NAME
        attestation.action_check()
        self.assertEqual(attestation.state, "checked")
        with self.assertRaises(UserError):
            attestation.birth_date = date(1975, 3, 3)

    def test_birth_date_filled_from_employee(self):
        person = self._person("Born Teacher")
        self._signed(person)
        self.assertEqual(self._generate(person).birth_date, date(1980, 5, 4))

    def test_one_live_attestation_per_teacher_and_company(self):
        person = self._person("Unique Teacher")
        self._signed(person)
        attestation = self._generate(person)
        with self.assertRaisesRegex(UserError, "in progress"):
            self._generate(person)
        values = {"person_id": person.id, "company_id": self.env.company.id}
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env["his.acad.attestation"].sudo().create(values)
        attestation.action_cancel(reason="Asked twice")
        second = self._generate(person)
        second.sudo().state = "handed"
        self.assertEqual(self._generate(person).state, "generated", "a handed one is history")

    def test_report_file_name_as_french_user(self):
        # A3: the print name reads no removed field, in any language.
        self.env["res.lang"]._activate_lang("fr_FR")
        self.env.ref("base.module_his_hr_academic")._update_translations(["fr_FR"])
        person = self._person("Named Teacher")
        self._signed(person)
        attestation = self._generate(person)
        report = self.env.ref("his_hr_academic.report_acad_attestation").with_context(lang="fr_FR")
        name = safe_eval(report.print_report_name, {"object": attestation, "time": time})
        self.assertEqual(name, "attestation_" + attestation.name.replace("/", "-"))

    def test_no_to_complete_state(self):
        self.assertNotIn("to_complete", dict(STATES))
        self.assertFalse(hasattr(self.env["his.acad.attestation"], "action_to_complete"))

    def test_archived_teacher_still_generates(self):
        person = self._person("Gone Teacher")
        line = self._signed(person)
        employee = line.contract_id.employee_id
        employee.sudo().active = False
        self.assertEqual(self._generate(person).employee_id, employee)

    def test_cancel_needs_a_reason(self):
        person = self._person("Reason Teacher")
        self._signed(person)
        attestation = self._generate(person)
        attestation.action_check()
        with self.assertRaises(UserError):
            attestation.action_cancel(reason="")
        attestation.action_cancel(reason="Duplicate")
        self.assertEqual(attestation.state, "cancelled")
        self.assertIn("Duplicate", attestation.sudo().his_step_ids.mapped("reason"))

    def test_access_by_role(self):
        person = self._person("Access Teacher")
        self._signed(person)
        attestation = self._generate(person)
        Attestation = self.env["his.acad.attestation"]
        self.assertEqual(attestation.with_user(self.users["director"]).read(["name"])[0]["id"], attestation.id)
        for key in ("pedagogy", "quality", "finance", "campus", "integration"):
            with self.assertRaises(AccessError, msg=key):
                attestation.with_user(self.users[key]).read(["name"])
            with self.assertRaises(AccessError, msg=key):
                attestation.line_ids.with_user(self.users[key]).read(["module_label"])
        with self.assertRaises(AccessError):
            attestation.with_user(self.plain).read(["name"])
        with self.assertRaises(AccessError):
            Attestation.with_user(self.users["hr"]).create({"person_id": person.id, "company_id": self.env.company.id})
        with self.assertRaises(AccessError):
            attestation.with_user(self.users["hr"]).write({"state": "signed"})
        with self.assertRaises(AccessError):
            attestation.with_user(self.users["hr"]).unlink()
        with self.assertRaises(AccessError):
            attestation.with_user(self.users["director"]).action_check()
        foreign = self.env["res.company"].create({"name": "Not Mine Institute"})
        with self.assertRaises(AccessError):
            self._generate(person, company=foreign)
        with self.assertRaises(AccessError):
            self.env["his.acad.attestation.generate"].with_user(self.users["pedagogy"]).create(
                {"person_id": person.id}
            ).action_generate()
