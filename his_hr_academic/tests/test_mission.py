from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin
from .test_pay_run import PayMixin


@tagged("post_install", "-at_install")
class TestMission(PayMixin, ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()

    def _mission(self, kind="pfe", domain="mi_st", count=2, role="supervisor", person=None, user="pfe"):
        return (
            self.env["his.acad.mission"]
            .with_user(self.users[user])
            .create(
                {
                    "person_id": (person or self._person()).id,
                    "semester_id": self.semester.id,
                    "kind": kind,
                    "role": role,
                    "domain_group": domain,
                    "count": count,
                }
            )
        )

    def test_pfe_mi_st_amount(self):
        self.assertEqual(self._mission().sudo().amount, 1200 * 12 * 2)

    def test_master_kind_uses_15_hours(self):
        self.assertEqual(self._mission("master_dissertation", "shs_dsp", 1).sudo().amount, 1500 * 15)

    def test_jury_master_is_flat(self):
        mission = self._mission("jury_master", False, 3, role="examiner")
        self.assertEqual(mission.sudo().amount, 2500 * 3)

    def test_only_the_pfe_manager_confirms(self):
        mission = self._mission()
        with self.assertRaises(AccessError):
            mission.with_user(self.users["hr"]).action_his_confirm()
        mission.with_user(self.users["pfe"]).action_his_confirm()
        self.assertEqual(mission.state, "confirmed")
        with self.assertRaises(UserError):
            mission.with_user(self.users["pfe"]).write({"count": 5})

    def test_confirmed_missions_join_the_run(self):
        confirmed = self._mission()
        confirmed.with_user(self.users["pfe"]).action_his_confirm()
        draft = self._mission(person=self._person("Enseignant brouillon"))
        run = self._run()
        run.action_his_collect()
        line = run.line_ids.filtered(lambda p: p.mission_id == confirmed)
        self.assertEqual((line.kind, line.person_id, line.sudo().amount), ("mission", confirmed.person_id, 28800))
        self.assertFalse(run.line_ids.filtered(lambda p: p.mission_id == draft))
        run.action_his_collect()
        self.assertEqual(len(run.line_ids.filtered(lambda p: p.mission_id == confirmed)), 1)

    def test_each_manager_has_their_own_kinds(self):
        person = self._person()
        report = self._mission("internship_report", person=person, user="quality")
        project = self._mission("master_dissertation", person=person)
        for kind, user in (("internship_report", "pfe"), ("jury_master", "quality"), ("pfe", "quality")):
            with self.subTest(kind=kind), self.assertRaises(AccessError), self.cr.savepoint():
                self._mission(kind, person=person, user=user)
        for mission, user in ((report, "pfe"), (project, "quality"), (project, "hr")):
            other = mission.with_user(self.users[user])
            with self.subTest(user=user), self.assertRaises(AccessError):
                other.action_his_confirm()
            with self.subTest(user=user), self.assertRaises(AccessError), self.cr.savepoint():
                other.write({"count": 9})
        with self.assertRaises(AccessError), self.cr.savepoint():
            report.write({"kind": "pfe"})
        self.env.invalidate_all()
        report.action_his_confirm()
        project.action_his_confirm()
        self.assertEqual({report.state, project.state}, {"confirmed"})

    def test_pfe_manager_picks_teachers_and_writes_no_remark(self):
        person = self._person("Encadreur Unique")
        Person = self.env["his.person"].with_user(self.users["pfe"]).with_context(his_acad_pick_teacher=1)
        self.assertEqual([r["id"] for r in Person.web_name_search("Encadreur Unique", {})], person.ids)
        with self.assertRaises(AccessError):
            self.env["his.acad.remark"].with_user(self.users["pfe"]).create({"person_id": person.id, "body": "No"})

    def _bonus(self, run, kind, target=None, person=None, amount=None):
        name = {"domain_head": "flat_faculty_id", "specialty_head": "flat_specialty_id"}.get(kind, "flat_module_id")
        vals = {"run_id": run.id, "person_id": (person or self._person()).id, "flat_kind": kind}
        if target:
            vals[name] = target.id
        if amount is not None:
            vals["amount"] = amount
        wizard = self.env["his.acad.pay.flat.wizard"].with_user(self.users["hr"]).create(vals)
        wizard.action_add()
        return run.line_ids.sorted("id")[-1:]

    def _semester(self, year, season):
        first = int(year[:4]) + (season == "spring")
        start, end = (
            (f"{first}-02-10", f"{first}-06-30") if season == "spring" else (f"{first}-10-01", f"{first}-12-31")
        )
        Semester = self.env["his.academic.semester"]
        return Semester.search([("academic_year", "=", year), ("season", "=", season)]) or Semester.create(
            {"academic_year": year, "season": season, "date_start": start, "date_end": end}
        )

    def _run_of(self, semester):
        return self.env["his.acad.pay.run"].with_user(self.users["hr"]).create({"semester_id": semester.id})

    def test_module_lead_paid_once_a_semester(self):
        run, person, second = self._run(), self._person("Responsable un"), self._person("Collegue nouveau")
        with self.assertRaisesRegex(UserError, "which domain"):
            self._bonus(run, "module_lead", person=person)
        line = self._bonus(run, "module_lead", self.mod_a, person)
        self.assertIn(self.mod_a.name, line.subject_label)
        self.assertEqual(self._bonus(run, "module_lead", self.mod_b, person).sudo().amount, 8000)
        with self.assertRaisesRegex(UserError, "Responsable un"):
            self._bonus(run, "module_lead", self.mod_a, second)
        line.with_user(self.users["hr"]).action_his_remove_flat()
        self.assertTrue(self._bonus(run, "module_lead", self.mod_a, second))

    def test_yearly_bonus_paid_once_a_year(self):
        specialty = self.env["his.academic.specialty"].create(
            {"code": "TSP", "name": "Specialty", "faculty_id": self.mi.id}
        )
        fall, spring = self._semester("2031-2032", "fall"), self._semester("2031-2032", "spring")
        first, person, other = self._run_of(fall), self._person("Chef un"), self._person("Collegue nouveau")
        self._bonus(first, "specialty_head", specialty, person)
        domain = self._bonus(first, "domain_head", self.mi, person, amount=150000)
        self.assertEqual((domain.sudo().amount, "MI" in domain.subject_label), (150000, True))
        second = self._run_of(spring)
        for kind, target in (("specialty_head", specialty), ("domain_head", self.mi)):
            with self.subTest(kind=kind), self.assertRaisesRegex(UserError, "already paid"):
                self._bonus(second, kind, target, other, amount=1000)
        third = self._run_of(self._semester("2032-2033", "fall"))
        self.assertTrue(self._bonus(third, "specialty_head", specialty, person))

    def test_old_bonus_without_a_target_counts(self):
        """A yearly fee entered before 2026-12-22 names no specialty: the same teacher is not paid twice."""
        person = self._person()
        first = self._run_of(self._semester("2031-2032", "fall"))
        old = {"run_id": first.id, "person_id": person.id, "kind": "flat", "flat_kind": "domain_head", "amount": 1}
        self.env["his.acad.pay.line"].sudo().create(old)
        second = self._run_of(self._semester("2031-2032", "spring"))
        with self.assertRaisesRegex(UserError, "already paid"):
            self._bonus(second, "domain_head", self.mi, person, amount=1000)

    def test_finance_opens_a_run_with_missions(self):
        mission = self._mission()
        mission.action_his_confirm()
        run = self._run()
        run.action_his_collect()
        run.sudo().state = "sent_finance"
        self.env.invalidate_all()
        seen = run.with_user(self.users["finance"]).web_read({"line_ids": {"fields": {"subject_label": {}}}})
        self.assertIn("x2", seen[0]["line_ids"][0]["subject_label"])

    def test_domain_head_has_no_default_amount(self):
        with self.assertRaisesRegex(UserError, "more than 0"):
            self._bonus(self._run(), "domain_head", self.mi)

    def test_flat_fee_prefilled_and_editable(self):
        run = self._run()
        Wizard = self.env["his.acad.pay.flat.wizard"].with_user(self.users["hr"])
        person = self._person()
        specialty = self.env["his.academic.specialty"].create(
            {"code": "TSF", "name": "Specialty", "faculty_id": self.mi.id}
        )
        wizard = Wizard.create(
            {
                "run_id": run.id,
                "person_id": person.id,
                "flat_kind": "specialty_head",
                "flat_specialty_id": specialty.id,
            }
        )
        self.assertEqual(wizard.amount, 120000)
        self.assertEqual(Wizard.new({"flat_kind": "module_lead"}).amount, 8000)
        wizard.amount = 100000
        wizard.action_add()
        line = run.line_ids.filtered(lambda p: p.kind == "flat")
        self.assertEqual((line.flat_kind, line.person_id, line.sudo().amount), ("specialty_head", person, 100000))
        run.action_his_compute()
        self.assertEqual(line.sudo().amount, 100000, "a flat fee is never recomputed")
        with self.assertRaises(AccessError):
            Wizard.with_user(self.users["quality"]).create(
                {"run_id": run.id, "person_id": person.id, "flat_kind": "module_lead"}
            ).action_add()

    def test_negative_amounts_refused(self):
        run = self._run()
        wizard = (
            self.env["his.acad.pay.flat.wizard"]
            .with_user(self.users["hr"])
            .create({"run_id": run.id, "person_id": self._person().id, "flat_kind": "other", "amount": -120000})
        )
        with self.assertRaises(UserError):
            wizard.action_add()
        self.assertFalse(run.line_ids)
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env["his.acad.mission.rate"].sudo().create(
                {"kind": "jury_master", "domain_group": "eco", "fee": -1, "hours": 0}
            )

    def test_wrong_flat_fee_removed(self):
        run = self._run()
        self.env["his.acad.pay.flat.wizard"].with_user(self.users["hr"]).create(
            {"run_id": run.id, "person_id": self._person().id, "flat_kind": "other", "amount": 8000}
        ).action_add()
        line = run.line_ids
        line.with_user(self.users["hr"]).action_his_remove_flat()
        self.assertFalse(line.exists())
        self.env["his.acad.pay.flat.wizard"].with_user(self.users["hr"]).create(
            {"run_id": run.id, "person_id": self._person("Autre").id, "flat_kind": "other", "amount": 8000}
        ).action_add()
        run.sudo().state = "table"
        with self.assertRaises(UserError):
            run.line_ids.with_user(self.users["hr"]).action_his_remove_flat()

    def test_mission_confirm_refused_after_table(self):
        run = self._run()
        run.sudo().state = "table"
        mission = self._mission()
        with self.assertRaises(UserError):
            mission.with_user(self.users["pfe"]).action_his_confirm()
        self.assertEqual(mission.state, "draft")

    def test_payee_is_a_teacher(self):
        run = self._run()
        student = self.env["his.person"].sudo().create({"name": "Etudiant", "type_personne": "etudiant"})
        Wizard = self.env["his.acad.pay.flat.wizard"].with_user(self.users["hr"])
        with self.assertRaisesRegex(UserError, "is not a teacher"):
            Wizard.create(
                {"run_id": run.id, "person_id": student.id, "flat_kind": "other", "amount": 5000}
            ).action_add()
        self.assertFalse(run.line_ids)
        with self.assertRaisesRegex(UserError, "is not a teacher"), self.cr.savepoint():
            self._mission(person=student)
        mission = self._mission()
        with self.assertRaisesRegex(UserError, "is not a teacher"), self.cr.savepoint():
            mission.write({"person_id": student.id})
        mission.person_id.sudo().write({"rang_academique": False, "type_personne": "etudiant"})
        with self.assertRaisesRegex(UserError, "is not a teacher"):
            mission.action_his_confirm()

    def test_officer_adds_no_flat_fee_for_themselves(self):
        run = self._run()
        officer = self.users["hr"]
        Wizard = self.env["his.acad.pay.flat.wizard"].with_user(officer)
        Person = self.env["his.person"].sudo()
        # The login came after the employee record: the person keeps its own contact.
        employee = self.env["hr.employee"].sudo().create({"name": "FA employee"})
        employee.user_id = officer
        self.assertNotEqual(employee.person_id.partner_id, officer.partner_id)
        by_login = Person.create({"name": "FA", "type_personne": "employe", "partner_id": officer.partner_id.id})
        for person in (by_login, employee.person_id):
            with self.subTest(person.name), self.assertRaisesRegex(UserError, "for yourself"):
                Wizard.create(
                    {"run_id": run.id, "person_id": person.id, "flat_kind": "other", "amount": 5000}
                ).action_add()
        self.assertFalse(run.line_ids)

    def test_confirmed_mission_keeps_its_amount(self):
        mission = self._mission()
        mission.action_his_confirm()
        agreed = mission.sudo().amount
        rates = self.env["his.acad.mission.rate"].search([("kind", "=", mission.kind)])
        rates.with_user(self.users["hr"]).write({"fee": rates[0].fee + 1000})
        self.env.invalidate_all()
        self.assertEqual(mission.sudo().amount, agreed)
        run = self._run()
        run.with_user(self.users["hr"]).action_his_collect()
        self.assertEqual(run.line_ids.filtered("mission_id").amount, agreed)
        self.assertGreater(self._mission(person=mission.person_id).sudo().amount, agreed)
        step = self.env["his.acad.step"].search([("res_model", "=", "his.acad.mission.rate")], limit=1)
        self.assertEqual((step.step, step.user_id), ("Rate changed", self.users["hr"]))
