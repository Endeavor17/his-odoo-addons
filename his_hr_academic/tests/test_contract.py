from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_interview import InterviewMixin


class ContractMixin:
    @classmethod
    def _contract_setup(cls):
        cls._need_setup()
        cls.mod_flp = cls.env["his.academic.module"].create(
            {"code": "FLP10N", "name": "Flipped module", "faculty_id": cls.mi.id, "hours_lecture": 1.5, "weeks": 12}
        )

    def _person(self, name="Enseignant Test", rank="MCA"):
        return (
            self.env["his.person"]
            .sudo()
            .create({"name": name, "type_personne": "enseignant", "rang_academique": rank, "email": "t@example.dz"})
        )

    def _sheet(self, person, modes=("classroom",), modules=None, semester=None):
        modules = modules or [self.mod_a] * len(modes)
        sheet = (
            self.env["his.acad.sheet"]
            .sudo()
            .create(
                {
                    "person_id": person.id,
                    "semester_id": (semester or self.semester).id,
                    "line_ids": [
                        (0, 0, {"module_id": m.id, "mode": mode, "hours_lecture": 1.5, "weeks": 12})
                        for mode, m in zip(modes, modules, strict=True)
                    ],
                }
            )
        )
        sheet.state = "sent"
        return sheet

    def _contracts(self, person):
        return self.env["his.acad.contract"].sudo().search([("person_id", "=", person.id)], order="id")

    def _make(self, sheet):
        return self.env["his.acad.contract"].sudo()._his_from_lines(sheet.line_ids)


@tagged("post_install", "-at_install")
class TestContract(ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()

    def test_sent_sheet_creates_main_contract(self):
        _need, app = self._validated(email="c1@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        app.his_staff_person_id.sudo().write({"type_personne": "enseignant", "rang_academique": "MCA"})
        app.with_user(self.users["hr"]).action_his_acad_prepare_sheet()
        sheet = self.env["his.acad.sheet"].search([("applicant_id", "=", app.id)])
        sheet.with_user(self.users["pedagogy"]).action_send()
        contract = self._contracts(sheet.person_id)
        self.assertEqual((contract.kind, contract.state), ("hr04", "created"))
        self.assertEqual(contract.line_ids, sheet.line_ids)
        employee = contract.employee_id
        self.assertEqual(employee.person_id, sheet.person_id)
        version = employee.sudo().version_id
        self.assertEqual(version.contract_type_id, self.env.ref("his_hr_base.contract_type_dz_vacataire"))
        self.assertEqual(
            (version.contract_date_start, version.contract_date_end),
            (self.semester.date_start, self.semester.date_end),
        )
        self.assertIn("File created", contract.his_step_ids.mapped("step"))

    def test_flipped_only_is_hr05(self):
        person = self._person()
        contract = self._make(self._sheet(person, modes=("flipped",), modules=[self.mod_flp]))
        self.assertEqual(contract.kind, "hr05")

    def test_flipped_with_classroom_goes_on_amendment(self):
        person = self._person()
        self._make(self._sheet(person, modes=("classroom", "flipped"), modules=[self.mod_a, self.mod_flp]))
        main, amendment = self._contracts(person)
        self.assertEqual((main.kind, amendment.kind), ("hr04", "hr06"))
        self.assertEqual(amendment.parent_id, main)
        self.assertEqual(amendment.line_ids.mode, "flipped")

    def test_later_lines_are_an_amendment(self):
        person = self._person()
        self._make(self._sheet(person, modes=("flipped",), modules=[self.mod_flp]))
        self._make(self._sheet(person, modes=("classroom",)))
        main, amendment = self._contracts(person)
        self.assertEqual((main.kind, amendment.kind, amendment.parent_id), ("hr05", "hr06", main))

    def test_sheet_sent_twice_one_contract(self):
        person = self._person()
        sheet = self._sheet(person)
        self._make(sheet)
        self._make(sheet)
        self.assertEqual(len(self._contracts(person)), 1)
        self.assertEqual(len(self.env["hr.employee"].sudo().search([("person_id", "=", person.id)])), 1)

    def test_staff_who_teaches_keeps_version(self):
        cdi = self.env.ref("his_hr_base.contract_type_dz_cdi", raise_if_not_found=False) or self.env[
            "hr.contract.type"
        ].create({"name": "CDI test"})
        staff = self.env["hr.employee"].create({"name": "Staff Teacher", "contract_type_id": cdi.id})
        person = staff.person_id
        person.sudo().write({"type_personne": "enseignant", "rang_academique": "MAA"})
        contract = self._make(self._sheet(person))
        self.assertEqual(contract.employee_id, staff)
        self.assertEqual(len(self.env["hr.employee"].sudo().search([("person_id", "=", person.id)])), 1)
        self.assertEqual(staff.sudo().version_id.contract_type_id, cdi)
        self.assertFalse(staff.sudo().his_is_vacataire)
        self.assertTrue(staff.sudo().version_id.his_on_pay_sheet)

    def test_line_rates(self):
        person = self._person(rank="MCA")
        self._make(self._sheet(person, modes=("classroom", "flipped"), modules=[self.mod_a, self.mod_flp]))
        classroom, flipped = self._contracts(person).line_ids.sorted(lambda line: line.mode != "classroom")
        # in-presence: 2,500 + MCA supplement in MI (1,100); Flipped INFO: 4,850 whatever the grade
        self.assertEqual(
            (classroom.rate_family, classroom.rate_domain, classroom.hourly_rate), ("in_presence", "MI", 3600)
        )
        self.assertEqual(classroom.planned_amount, 3600 * 18)
        self.assertEqual(
            (flipped.rate_family, flipped.rate_domain, flipped.hourly_rate), ("flipped_content", "info", 4850)
        )
        self.assertAlmostEqual(flipped.planned_amount, 4850 * 18 * 1.3)

    def test_missing_rank_blocks_the_check_with_a_clear_message(self):
        person = self._person(rank=False)
        contract = self._make(self._sheet(person))
        self.assertEqual(contract.line_ids.hourly_rate, 0)
        with self.assertRaisesRegex(UserError, "No hourly rate"):
            contract.with_user(self.users["hr"]).action_check()

    def test_rate_override_only_before_generation(self):
        person = self._person()
        contract = self._make(self._sheet(person))
        line = contract.line_ids
        line.with_user(self.users["hr"]).hourly_rate = 4000
        self.assertEqual(line.planned_amount, 4000 * 18)
        with self.assertRaises(AccessError):
            line.with_user(self.users["pedagogy"]).hourly_rate = 4100
        with self.assertRaises(UserError):
            line.with_user(self.users["hr"]).hours_lecture = 3
        contract.sudo().state = "generated"
        with self.assertRaises(UserError):
            line.with_user(self.users["hr"]).hourly_rate = 4200

    def test_check_and_cancel_by_role(self):
        person = self._person()
        contract = self._make(self._sheet(person))
        for user in (self.users["pedagogy"], self.users["director"], self.plain):
            with self.assertRaises(AccessError):
                contract.with_user(user).action_check()
        contract.with_user(self.users["hr"]).action_check()
        self.assertEqual(contract.state, "checked")
        lines = contract.line_ids
        with self.assertRaises(AccessError):
            contract.with_user(self.users["hr"]).write({"state": "signed"})
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).action_cancel(reason=" ")
        self._reason(contract, "action_cancel", "Teacher withdrew", self.users["hr"])
        self.assertEqual(contract.state, "cancelled")
        self.assertFalse(contract.line_ids)
        self.assertFalse(lines.contract_id, "lines free again for a new contract")
        step = contract.sudo().his_step_ids.filtered(lambda s: s.step == "Contract cancelled")
        self.assertEqual((step.decision, step.reason), ("rejected", "Teacher withdrew"))

    def test_contract_created_only_by_odoo(self):
        person = self._person()
        with self.assertRaises(AccessError):
            self.env["his.acad.contract"].with_user(self.users["hr"]).create(
                {"person_id": person.id, "semester_id": self.semester.id, "kind": "hr04"}
            )

    def test_who_reads_contracts(self):
        contract = self._make(self._sheet(self._person()))
        for key in ("hr", "pedagogy", "director"):
            self.assertTrue(contract.with_user(self.users[key]).read(["name", "state"]))
        for user in (self.plain, self.users["campus"], self.users["quality"]):
            with self.assertRaises(AccessError):
                contract.with_user(user).read(["name"])
        self.env.invalidate_all()
        self.assertTrue(contract.with_user(self.users["director"]).his_step_ids)
