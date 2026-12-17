from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, tagged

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
        sheet.state = "accepted"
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

    def test_accepted_offer_creates_main_contract(self):
        _need, app = self._validated(email="c1@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        app.his_staff_person_id.sudo().write({"type_personne": "enseignant", "rang_academique": "MCA"})
        app.with_user(self.users["hr"]).action_his_acad_prepare_sheet()
        sheet = self.env["his.acad.sheet"].search([("applicant_id", "=", app.id)])
        self._send_offer(sheet, accept=True)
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

    def test_academic_groups_search_contracts_by_teacher(self):
        # Faculty Affairs have no read on persons: the search box looks in a stored copy of the
        # teacher's name, never in the person record.
        person = self._person(name="Searchable Teacher")
        contract = self._make(self._sheet(person))
        arch = self.env["his.acad.contract"].get_views([(False, "search")])["views"]["search"]["arch"]
        self.assertIn('name="person_name"', arch)
        self.assertNotIn('name="person_id"', arch)
        self.env.invalidate_all()
        found = (
            self.env["his.acad.contract"].with_user(self.users["hr"]).search([("person_name", "ilike", "Searchable")])
        )
        self.assertIn(contract.id, found.ids)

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

    # --- review 5.1 -----------------------------------------------------------------

    def _draft_line(self):
        _need, app = self._validated(email="r51@example.dz", need_modules=self.mod_a)
        app.with_user(self.users["hr"]).action_his_acad_prepare_sheet()
        return self.env["his.acad.sheet"].search([("applicant_id", "=", app.id)]).line_ids

    def test_programme_head_cannot_set_rate_on_draft_line(self):
        line = self._draft_line()
        for vals in ({"hourly_rate": 99999, "sequence": 11}, {"rate_domain": "SHS", "weeks": 13}):
            with self.assertRaises(AccessError):
                line.with_user(self.users["pedagogy"]).write(vals)
        with self.assertRaises(AccessError):
            self.env["his.acad.sheet.line"].with_user(self.users["pedagogy"]).create(
                {"sheet_id": line.sheet_id.id, "module_id": self.mod_b.id, "hourly_rate": 99999}
            )

    def test_line_contract_link_not_writable_by_rpc(self):
        other = self._make(self._sheet(self._person(name="Other")))
        line = self._draft_line()
        for user in (self.users["pedagogy"], self.users["hr"]):
            for vals in ({"contract_id": other.id}, {"flp_key": "C02-001"}):
                with self.assertRaises(AccessError):
                    line.with_user(user).write(vals)

    def test_grade_change_after_generation_keeps_rate(self):
        person = self._person(rank="MCA")
        contract = self._make(self._sheet(person))
        line = contract.line_ids
        line.with_user(self.users["hr"]).hourly_rate = 4000
        contract.sudo().state = "signed"
        person.rang_academique = "PROF"
        self.mod_a.sudo().faculty_id = self.eco
        self.env.flush_all()
        self.assertEqual((line.hourly_rate, line.rate_domain, line.planned_amount), (4000, "MI", 4000 * 18))

    def test_check_refuses_zero_rate_after_grid_fixed(self):
        rate = self.env["his.acad.rate"].search(
            [("family", "=", "in_presence"), ("grade", "=", "MCA"), ("domain", "=", "MI")]
        )
        amount = rate.amount
        rate.unlink()
        contract = self._make(self._sheet(self._person(rank="MCA")))
        self.assertEqual(contract.line_ids.hourly_rate, 0)
        self.env["his.acad.rate"].create({"family": "in_presence", "grade": "MCA", "domain": "MI", "amount": amount})
        contract.with_user(self.users["hr"]).action_check()
        self.assertEqual(contract.line_ids.hourly_rate, amount, "the grid's rate is taken at the check")
        zero = self._make(self._sheet(self._person(name="Zero")))
        with self.assertRaises(UserError):
            zero.line_ids.with_user(self.users["hr"]).hourly_rate = -5
        with self.assertRaises(ValidationError):
            zero.line_ids.sudo().hourly_rate = -5

    def test_rate_override_from_contract_form(self):
        contract = self._make(self._sheet(self._person()))
        with Form(contract.with_user(self.users["hr"])) as form, form.line_ids.edit(0) as line:
            line.hourly_rate = 3900
        self.assertEqual(contract.line_ids.hourly_rate, 3900)
        with self.assertRaises(AccessError):
            contract.with_user(self.users["hr"]).write({"line_ids": [(1, contract.line_ids.id, {"weeks": 3})]})
        with self.assertRaises(AccessError):
            contract.with_user(self.users["hr"]).write({"company_id": self.env.company.id})

    def test_flipped_amount_counts_lecture_hours_only(self):
        person = self._person()
        sheet = self._sheet(person, modes=("flipped",), modules=[self.mod_flp])
        sheet.line_ids.sudo().write({"hours_td": 1.5, "hours_tp": 1.5})
        line = self._make(sheet).line_ids
        self.assertAlmostEqual(line.planned_amount, 4850 * 1.5 * 12 * 1.3)

    def test_archived_former_staff_gets_vacataire_version(self):
        cdi = self.env.ref("his_hr_base.contract_type_dz_cdi")
        former = self.env["hr.employee"].create({"name": "Former Staff", "contract_type_id": cdi.id})
        person = former.person_id
        person.sudo().write({"type_personne": "enseignant", "rang_academique": "MAA"})
        former.action_archive()
        contract = self._make(self._sheet(person))
        self.assertEqual(contract.employee_id, former)
        self.assertTrue(former.active)
        self.assertTrue(
            former.sudo().his_is_vacataire
            or former.sudo().version_ids.filtered(
                lambda v: (
                    v.contract_type_id == self.env.ref("his_hr_base.contract_type_dz_vacataire")
                    and v.date_version == self.semester.date_start
                )
            )
        )

    def test_cancel_main_cancels_its_amendments_and_keeps_its_lines(self):
        person = self._person()
        self._make(self._sheet(person, modes=("classroom", "flipped"), modules=[self.mod_a, self.mod_flp]))
        main, amendment = self._contracts(person)
        self._reason(main, "action_cancel", "Teacher withdrew", self.users["hr"])
        self.assertEqual((main.state, amendment.state), ("cancelled", "cancelled"))
        self.assertTrue(main.line_ids, "a cancelled contract keeps the modules it covered")
        self.assertTrue(main.total_amount)

    def test_contract_form_noop_line_command(self):
        contract = self._make(self._sheet(self._person()))
        line = contract.line_ids
        contract.with_user(self.users["hr"]).write({"line_ids": [(1, line.id, {"weeks": line.weeks})]})

    def test_rate_domain_unknown_to_the_grid_refused(self):
        contract = self._make(self._sheet(self._person()))
        contract.with_user(self.users["hr"]).action_check()
        with self.assertRaises(UserError):
            contract.line_ids.with_user(self.users["hr"]).rate_domain = "XX"
        with self.assertRaises(UserError):
            contract.line_ids.with_user(self.users["hr"]).hourly_rate = 0

    def test_vacataire_contract_opens_no_contract_end_deadline(self):
        contract = self._make(self._sheet(self._person(name="No Deadline")))
        deadlines = (
            self.env["his.hr.deadline"]
            .sudo()
            .search(
                [
                    ("employee_id", "=", contract.employee_id.id),
                    ("kind", "in", ("contract_end", "trial_end")),
                    ("state", "!=", "cancelled"),
                ]
            )
        )
        self.assertFalse(deadlines, "a vacataire's semester end is not a staff end of contract")

    def test_programme_head_cannot_read_line_rates(self):
        contract = self._make(self._sheet(self._person(name="Rates Hidden")))
        line = contract.line_ids
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            line.with_user(self.users["pedagogy"]).read(["hourly_rate"])
        with self.assertRaises(AccessError):
            line.with_user(self.users["pedagogy"]).read(["planned_amount"])
        self.assertTrue(line.with_user(self.users["pedagogy"]).read(["module_id", "planned_hours"]))
        self.assertTrue(line.with_user(self.users["director"]).read(["hourly_rate", "planned_amount"]))

    def test_sender_is_not_a_follower(self):
        sheet = self._sheet(self._person())
        contract = (
            self.env["his.acad.contract"].with_user(self.users["pedagogy"]).sudo()._his_from_lines(sheet.line_ids)
        )
        self.assertFalse(contract.message_partner_ids & self.users["pedagogy"].partner_id)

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
        with self.assertRaises(UserError):  # AccessError is a UserError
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
        self.assertEqual(lines.contract_id, contract, "the cancelled contract keeps its modules")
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
        for key in ("hr", "director"):
            self.assertTrue(contract.with_user(self.users[key]).read(["name", "state"]))
        # Programme heads have no step in process 02 and must not read the contract files (review 5.2 I-3).
        for user in (self.plain, self.users["pedagogy"], self.users["campus"], self.users["quality"]):
            with self.assertRaises(AccessError):
                contract.with_user(user).read(["name"])
        self.env.invalidate_all()
        self.assertTrue(contract.with_user(self.users["director"]).his_step_ids)

    def test_off_grid_rate_on_a_contract_needs_a_reason(self):
        contract = self._make(self._sheet(self._person())).with_user(self.users["hr"])
        line = contract.line_ids
        line.hourly_rate = 4000
        contract.action_check()
        contract.sudo().state = "complete"
        with self.assertRaisesRegex(UserError, "reason of the exception"):
            contract.action_generate()
        with Form(contract) as form, form.line_ids.edit(0) as row:  # l'ecran permet de le dire
            row.rate_reason = "Agreed with the Director"
        contract.action_generate()
        self.assertTrue(
            self.env["his.acad.step"].search(
                [("res_model", "=", line._name), ("res_id", "=", line.id), ("step", "=", "Rate exception")]
            )
        )

    def test_domain_change_is_logged(self):
        contract = self._make(self._sheet(self._person())).with_user(self.users["hr"])
        line = contract.line_ids
        other = "DSP" if line.rate_domain != "DSP" else "MI"
        line.rate_domain = other
        step = self.env["his.acad.step"].search([("res_model", "=", line._name), ("step", "=", "Rate domain changed")])
        self.assertIn(other, step.reason)
