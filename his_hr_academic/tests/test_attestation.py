from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin
from .test_pay_run import PayMixin

YEAR = "2026-2027"


class AttestationMixin(PayMixin):
    @classmethod
    def _attestation_setup(cls):
        cls._contract_setup()
        cls.fall = cls.env["his.academic.semester"].create(
            {"academic_year": YEAR, "season": "fall", "date_start": "2026-10-17", "date_end": "2027-02-04"}
        )
        cls.last_year = cls.env["his.academic.semester"].create(
            {"academic_year": "2025-2026", "season": "spring", "date_start": "2026-02-15", "date_end": "2026-06-30"}
        )

    def _signed(self, person, module=None, semester=None, state="signed", hours=2):
        sheet = self._sheet(person, modules=[module or self.mod_a], semester=semester)
        sheet.line_ids.sudo().write({"hours_lecture": hours})
        for contract in self._make(sheet):
            contract.sudo().state = state
        return sheet.line_ids

    def _confirmed_mission(self, person, kind="pfe", count=2, confirm=True):
        mission = (
            self.env["his.acad.mission"]
            .with_user(self.users["quality"])
            .create(
                {
                    "person_id": person.id,
                    "semester_id": self.semester.id,
                    "kind": kind,
                    "domain_group": "mi_st",
                    "count": count,
                }
            )
        )
        if confirm:
            mission.action_his_confirm()
        return mission

    def _generate(self, persons=None, year=YEAR, company=None):
        wizard = (
            self.env["his.acad.attestation.generate"]
            .with_user(self.users["hr"])
            .create(
                {
                    "academic_year": year,
                    "company_id": (company or self.env.company).id,
                    "person_id": persons.id if persons else False,
                }
            )
        )
        action = wizard.action_generate()
        return self.env["his.acad.attestation"].browse(action["domain"][0][2]).with_user(self.users["hr"])


@tagged("post_install", "-at_install")
class TestAttestation(AttestationMixin, ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._attestation_setup()

    def test_snapshot_lines_of_signed_contracts_of_the_year(self):
        person = self._person("Attested Teacher")
        line = self._signed(person)
        attestation = self._generate(person)
        self.assertEqual(len(attestation), 1)
        self.assertTrue(attestation.name.startswith("ATT/"))
        self.assertEqual((attestation.state, attestation.academic_year), ("generated", YEAR))
        self.assertEqual(attestation.employee_id, line.contract_id.employee_id)
        row = attestation.teaching_line_ids
        self.assertEqual(
            (row.module_id, row.semester_id, row.mode, row.hours, row.sheet_line_id, row.manual),
            (self.mod_a, self.semester, "classroom", 24, line, False),
        )
        self.assertEqual(attestation.total_hours, 24)
        self.assertIn("Attestation generated", attestation.sudo().his_step_ids.mapped("step"))

    def test_only_signed_contracts_and_confirmed_missions(self):
        person = self._person("Filtered Teacher")
        kept = self._signed(person)
        self._signed(person, module=self.mod_b, state="created")
        self._signed(person, module=self.mod_b, state="cancelled")
        self._signed(person, module=self.mod_flp, semester=self.last_year)
        other = self.env["res.company"].create({"name": "Other Institute"})
        elsewhere = self._signed(person, module=self.mod_eco)
        elsewhere.contract_id.sudo().company_id = other
        handed = self._signed(person, module=self.mod_b, semester=self.fall, state="handed")
        confirmed = self._confirmed_mission(person)
        self._confirmed_mission(person, kind="jury_master", confirm=False)
        attestation = self._generate(person)
        self.assertEqual(attestation.teaching_line_ids.sheet_line_id, kept | handed)
        self.assertEqual(attestation.mission_line_ids.mission_id, confirmed)
        self.assertEqual((attestation.mission_line_ids.mission_kind, attestation.mission_line_ids.count), ("pfe", 2))

    def test_hours_paid_from_pay_line_else_planned(self):
        person = self._person("Paid Teacher")
        paid = self._signed(person)
        planned = self._signed(person, module=self.mod_b, semester=self.fall, hours=1)
        self._attend(paid, 1.0, 2)
        run = self._computed()
        self.assertEqual(self._pay(run, paid).hours_deducted, 3)
        attestation = self._generate(person)
        row = attestation.teaching_line_ids.filtered(lambda r: r.sheet_line_id == paid)
        self.assertEqual(row.hours, 24, "a run not sent to Finance yet: the planned hours")
        attestation.with_user(self.users["hr"]).action_cancel(reason="Pay table now sent")
        run.sudo().state = "sent_finance"
        attestation = self._generate(person)
        rows = attestation.teaching_line_ids
        self.assertEqual(rows.filtered(lambda r: r.sheet_line_id == paid).hours, 21, "hours paid: 24 - 3")
        self.assertEqual(rows.filtered(lambda r: r.sheet_line_id == planned).hours, 12)
        self.assertEqual(attestation.total_hours, 33)

    def test_hours_of_flipped_content_line(self):
        person = self._person("Flipped Teacher")
        line = self._signed(person, module=self.mod_flp)
        line.sudo().write({"mode": "flipped", "hours_td": 1})
        self.assertEqual(line.rate_family, "flipped_content")
        attestation = self._generate(person)
        self.assertEqual(attestation.teaching_line_ids.hours, 24, "content paid on the lecture hours: 2 h x 12")
        attestation.action_cancel(reason="Pay table now sent")
        line.sudo().flp_done = True
        run = self._computed()
        run.sudo().state = "sent_finance"
        self.assertEqual(self._pay(run, line).kind, "annex01")
        self.assertEqual(self._generate(person).teaching_line_ids.hours, 24, "annex 01 has no hours on its pay line")

    def test_regenerate_keeps_manual_rows(self):
        person = self._person("Completed Teacher")
        self._signed(person)
        attestation = self._generate(person)
        attestation.action_to_complete(reason="Two juries missing")
        attestation.write(
            {"line_ids": [(0, 0, {"kind": "mission", "mission_kind": "jury_master", "role": "examiner", "count": 2})]}
        )
        manual = attestation.mission_line_ids
        self.assertTrue(manual.manual)
        self._confirmed_mission(person)
        attestation.action_regenerate()
        self.assertEqual(attestation.state, "generated")
        self.assertIn(manual, attestation.mission_line_ids)
        self.assertEqual(len(attestation.mission_line_ids), 2, "the new confirmed mission is taken")
        auto = attestation.teaching_line_ids
        with self.assertRaises(UserError):
            auto.with_user(self.users["hr"]).write({"hours": 99})
        with self.assertRaises(UserError):
            auto.with_user(self.users["hr"]).unlink()
        attestation.action_check()
        with self.assertRaises(UserError):
            manual.with_user(self.users["hr"]).write({"count": 3})

    def test_unique_live_attestation_per_teacher_year_company(self):
        person = self._person("Unique Teacher")
        self._signed(person)
        attestation = self._generate(person)
        with self.assertRaises(UserError):
            self._generate(person)
        values = {"person_id": person.id, "academic_year": YEAR, "company_id": self.env.company.id}
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env["his.acad.attestation"].sudo().create(values)
        attestation.action_cancel(reason="Wrong year")
        self.assertEqual(self._generate(person).state, "generated")

    def test_nothing_to_attest_is_refused(self):
        person = self._person("Idle Teacher")
        with self.assertRaisesRegex(UserError, "Idle Teacher"):
            self._generate(person)

    def test_archived_teacher_still_generates(self):
        person = self._person("Gone Teacher")
        line = self._signed(person)
        employee = line.contract_id.employee_id
        employee.sudo().active = False
        attestation = self._generate(person)
        self.assertEqual(attestation.employee_id, employee)

    def test_to_complete_and_cancel_need_a_reason(self):
        person = self._person("Reason Teacher")
        self._signed(person)
        attestation = self._generate(person)
        with self.assertRaises(UserError):
            attestation.action_to_complete(reason=" ")
        attestation.action_to_complete(reason="PFE missing")
        self.assertEqual(attestation.state, "to_complete")
        with self.assertRaises(UserError):
            attestation.action_check()
        attestation.action_regenerate()
        attestation.action_check()
        self.assertEqual(attestation.state, "checked")
        with self.assertRaises(UserError):
            attestation.action_cancel(reason="")
        attestation.action_cancel(reason="Duplicate")
        self.assertEqual(attestation.state, "cancelled")
        steps = attestation.sudo().his_step_ids
        self.assertIn("PFE missing", steps.mapped("reason"))
        self.assertIn("Duplicate", steps.mapped("reason"))

    def test_wizard_generates_for_every_teacher_without_one(self):
        first, second, waiting = (self._person(n) for n in ("Teacher One", "Teacher Two", "Teacher Wait"))
        self._signed(first)
        self._signed(second)
        self._signed(waiting, state="created")
        existing = self._generate(first)
        created = self._generate()
        self.assertEqual(created.person_id, second)
        self.assertEqual(self._generate().person_id.ids, [], "nothing left")
        self.assertEqual(existing.state, "generated")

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
                attestation.line_ids.with_user(self.users[key]).read(["hours"])
        with self.assertRaises(AccessError):
            attestation.with_user(self.plain).read(["name"])
        with self.assertRaises(AccessError):
            Attestation.with_user(self.users["hr"]).create(
                {"person_id": person.id, "academic_year": YEAR, "company_id": self.env.company.id}
            )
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
                {"academic_year": YEAR}
            ).action_generate()
