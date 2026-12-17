from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin


class PayMixin:
    def _paid_line(self, hours=2, modes=("classroom",), modules=None, person=None, state="signed"):
        """A signed contract line: 2 h x 12 weeks = 24 h at 3,600 DA (MCA, MI) by default."""
        sheet = self._sheet(person or self._person(), modes=modes, modules=modules)
        sheet.line_ids.sudo().write({"hours_lecture": hours})
        for contract in self._make(sheet):
            contract.sudo().state = state
        return sheet.line_ids

    def _attend(self, line, progress, absences=0):
        Import = self.env["his.acad.import"].sudo()
        row = Import.search([("source", "=", "registrar_attendance"), ("key", "=", f"att-{line.id}")]) or Import.create(
            {"source": "registrar_attendance", "key": f"att-{line.id}", "payload": {}, "state": "applied"}
        )
        line.sudo().write({"att_import_id": row.id, "att_progress": progress, "att_absences": absences})

    def _run(self):
        return self.env["his.acad.pay.run"].with_user(self.users["hr"]).create({"semester_id": self.semester.id})

    def _computed(self, *lines):
        run = self._run()
        run.action_his_collect()
        run.action_his_compute()
        return run

    def _pay(self, run, line):
        return run.line_ids.filtered(lambda p: p.sheet_line_id == line)


@tagged("post_install", "-at_install")
class TestPayRun(PayMixin, ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()
        # These tests walk the gap / justify flow: the "hold" setting (the default is now pro rata).
        cls.env.company.his_acad_short_progress = "hold"

    def test_full_progress_pays_planned_hours_minus_absences(self):
        line = self._paid_line()
        self._attend(line, 1.0, 2)
        run = self._computed()
        pay = self._pay(run, line)
        self.assertEqual((pay.kind, pay.planned_hours, pay.hours_due, pay.hours_deducted), ("teaching", 24, 24, 3))
        self.assertEqual((pay.hourly_rate, pay.amount, pay.gap), (3600, 75600, False))
        self.assertEqual(run.state, "computed")

    # --- Spec 2026-12-17: a dropped module pays its hours taught ------------------------

    def _drop(self, line, hours, state="dropped"):
        line.sudo().write({"drop_state": state, "hours_taught": hours})

    def test_dropped_line_pays_hours_taught(self):
        line = self._paid_line()
        self._attend(line, 0.5, 1)
        self._drop(line, 6)
        pay = self._pay(self._computed(), line)
        self.assertEqual((pay.hours_due, pay.hours_deducted, pay.amount, pay.gap), (6, 0, 21600, False))

    def test_untaught_or_replaced_lines_are_not_paid(self):
        untaught = self._paid_line()
        replaced = self._paid_line(person=self._person(name="Replaced Teacher"))
        self._drop(untaught, 0)
        self._drop(replaced, 0, state="replaced")
        run = self._computed()
        self.assertFalse(run.line_ids.filtered(lambda p: p.sheet_line_id in untaught | replaced))

    def test_collect_after_drop_pays_hours_taught(self):
        line = self._paid_line()
        self._attend(line, 1.0)
        run = self._computed()
        self.assertEqual(self._pay(run, line).amount, 86400)
        self._drop(line, 10)
        run.action_his_collect()
        run.action_his_compute()
        pay = self._pay(run, line)
        self.assertEqual((len(pay), pay.hours_due, pay.amount), (1, 10, 36000))

    def test_short_progress_holds_the_line(self):
        line = self._paid_line()
        self._attend(line, 0.75)
        run = self._computed()
        pay = self._pay(run, line)
        self.assertEqual((pay.gap, pay.gap_reason, pay.hours_due, pay.amount), (True, "progress", 24, 86400))
        self.assertEqual(run.state, "gaps")

    def test_short_progress_pro_rata_setting(self):
        self.env.company.his_acad_short_progress = "pro_rata"
        line = self._paid_line()
        self._attend(line, 0.75)
        pay = self._pay(self._computed(), line)
        self.assertEqual((pay.gap, pay.hours_due, pay.amount), (False, 18, 64800))

    def test_progress_over_100_not_paid_extra(self):
        line = self._paid_line()
        self._attend(line, 1.2)
        pay = self._pay(self._computed(), line)
        self.assertEqual((pay.hours_due, pay.amount, pay.gap), (24, 86400, False))

    def test_absences_never_make_a_negative_amount(self):
        line = self._paid_line()
        self._attend(line, 1.0, 20)
        pay = self._pay(self._computed(), line)
        self.assertEqual((pay.hours_deducted, pay.amount), (30, 0))

    def test_missing_attendance_is_a_gap(self):
        line = self._paid_line()
        pay = self._pay(self._computed(), line)
        self.assertEqual((pay.gap, pay.gap_reason), (True, "attendance"))

    def test_annex_01_paid_when_done_else_gap(self):
        line = self._paid_line(hours=1.5, modes=("flipped",), modules=[self.mod_flp])
        run = self._computed()
        pay = self._pay(run, line)
        self.assertEqual((pay.kind, pay.gap, pay.gap_reason), ("annex01", True, "annex01"))
        self.assertAlmostEqual(pay.amount, line.planned_amount)
        line.sudo().flp_done = True
        run.action_his_compute()
        self.assertEqual((pay.gap, run.state), (False, "computed"))

    def test_only_signed_contracts_are_collected(self):
        signed = self._paid_line()
        created = self._paid_line(person=self._person("Enseignant B"), state="created")
        cancelled = self._paid_line(person=self._person("Enseignant C"), state="cancelled")
        run = self._run()
        run.action_his_collect()
        self.assertEqual(run.line_ids.sheet_line_id, signed)
        self.assertFalse(self._pay(run, created) | self._pay(run, cancelled))

    def test_justify_needs_a_reason_and_clears_the_gap(self):
        line = self._paid_line()
        self._attend(line, 0.75)
        run = self._computed()
        pay = self._pay(run, line).with_user(self.users["hr"])
        with self.assertRaises(UserError):
            pay.action_his_justify(reason=" ")
        pay.action_his_justify(reason="Sessions made up in January", amount=80000)
        self.assertEqual((pay.gap_state, pay.amount, run.state), ("justified", 80000, "justified"))
        run.action_his_compute()
        self.assertEqual((pay.gap_state, pay.amount), ("justified", 80000), "same data: the justification stays")
        self._attend(line, 0.8)
        run.action_his_compute()
        self.assertEqual(pay.gap_state, "open", "the attendance changed: checked again")

    def test_return_sends_run_to_correction(self):
        line = self._paid_line()
        self._attend(line, 0.75)
        run = self._computed()
        self._pay(run, line).with_user(self.users["hr"]).action_his_return(reason="Check the January sessions")
        self.assertEqual((self._pay(run, line).gap_state, run.state), ("returned", "correction"))
        self.assertTrue(
            self.env["mail.activity"].sudo().search([("res_model", "=", "his.acad.pay.run"), ("res_id", "=", run.id)])
        )

    def test_one_run_per_semester(self):
        self._run()
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError), self.cr.savepoint():
            self._run()

    def test_every_transition_logs_a_step(self):
        line = self._paid_line()
        self._attend(line, 0.75)
        run = self._computed()
        self._pay(run, line).with_user(self.users["hr"]).action_his_justify(reason="Made up")
        steps = (
            self.env["his.acad.step"].sudo().search([("res_model", "=", "his.acad.pay.run"), ("res_id", "=", run.id)])
        )
        self.assertGreaterEqual(len(steps), 3)

    def test_pay_access_by_role(self):
        line = self._paid_line()
        self._attend(line, 1.0)
        run = self._computed()
        pay = self._pay(run, line)
        self.assertEqual(pay.with_user(self.users["hr"]).amount, 86400)
        Run = self.env["his.acad.pay.run"]
        self.assertFalse(Run.with_user(self.users["finance"]).search([]), "Finance waits for sent_finance")
        run.sudo().state = "sent_finance"
        self.assertEqual(Run.with_user(self.users["finance"]).search([]), run)
        self.assertEqual(pay.with_user(self.users["finance"]).amount, 86400)
        for key in ("pedagogy", "quality", "director", "campus", "integration"):
            with self.assertRaises(AccessError, msg=key):
                pay.with_user(self.users[key]).read(["amount"])
        with self.assertRaises(AccessError):
            pay.with_user(self.plain).read(["amount"])

    def test_attendance_not_seen_in_the_last_import_is_a_gap(self):
        line = self._paid_line()
        other = self._paid_line(person=self._person("Enseignant B"))
        self._attend(line, 1.0)
        self._attend(other, 1.0)
        line.att_import_id.last_seen = "2026-01-01 00:00:00"
        other.att_import_id.last_seen = "2026-01-05 06:00:00"
        run = self._computed()
        self.assertEqual(self._pay(run, line).gap_reason, "stale")
        self.assertFalse(self._pay(run, other).gap)

    def test_run_state_only_through_the_buttons(self):
        run = self._run().with_user(self.users["hr"])
        Semester = self.env["his.academic.semester"]
        other, third = (
            Semester.create(
                {
                    "academic_year": year,
                    "season": "fall",
                    "date_start": f"{year[:4]}-10-01",
                    "date_end": f"{year[5:]}-02-01",
                }
            )
            for year in ("2030-2031", "2031-2032")
        )
        for vals in ({"state": "sent_finance"}, {"sent_on": "2027-02-10"}, {"semester_id": other.id}):
            with self.assertRaises(AccessError, msg=vals):
                run.write(vals)
        with self.assertRaises(AccessError):
            self.env["his.acad.pay.run"].with_user(self.users["hr"]).create(
                {"semester_id": third.id, "state": "sent_finance"}
            )
        self.assertEqual(run.state, "collecting")

    def test_other_company_line_cannot_be_justified(self):
        other = self.env["res.company"].create({"name": "Autre societe paie"})
        run = self.env["his.acad.pay.run"].sudo().create({"semester_id": self.semester.id, "company_id": other.id})
        run.state = "gaps"
        line = (
            self.env["his.acad.pay.line"]
            .sudo()
            .create(
                {"run_id": run.id, "person_id": self._person().id, "kind": "teaching", "gap": True, "gap_state": "open"}
            )
        )
        with self.assertRaises(AccessError):
            line.with_user(self.users["hr"]).action_his_justify(reason="Not my company")
        self.assertEqual(line.gap_state, "open")

    def test_contract_signed_late_is_collected(self):
        first = self._paid_line()
        self._attend(first, 1.0)
        run = self._computed()
        late = self._paid_line(person=self._person("Enseignant tardif"))
        run.action_his_collect()
        run.action_his_compute()
        self.assertTrue(self._pay(run, late), "a contract signed after the first compute is paid too")
        self.assertEqual(len(self._pay(run, first)), 1)

    def test_justified_amount_stays_within_the_contract(self):
        line = self._paid_line()  # 24 h x 3,600 = 86,400 DA
        self._attend(line, 0.75)
        run = self._computed()
        pay = self._pay(run, line).with_user(self.users["hr"])
        for amount in (-1, 864000):
            with self.subTest(amount), self.assertRaisesRegex(UserError, "stays between 0"):
                pay.action_his_justify(reason="Made up", amount=amount)
        pay.action_his_justify(reason="Made up", amount=80000)
        self.assertIn("80000", run.his_step_ids.sorted("id")[-1].reason)
        pay.action_his_justify(reason="In full", amount=86400)
        self.assertEqual(pay.sudo().amount, 86400)

    def test_officer_who_teaches_does_not_justify_their_own_gap(self):
        officer = self.users["hr"]
        # The login came after the employee record: the person keeps its own contact.
        employee = self.env["hr.employee"].sudo().create({"name": "Officer who teaches"})
        employee.user_id = officer
        person = self._person("Officer who teaches")
        employee.person_id = person
        self.assertNotEqual(person.partner_id, officer.partner_id)
        mine, other = self._paid_line(person=person), self._paid_line()
        self._attend(mine, 0.75)
        self._attend(other, 0.75)
        run = self._computed()
        pay = self._pay(run, mine)
        both = (pay | self._pay(run, other)).with_user(officer)
        Wizard = self.env["his.acad.pay.justify.wizard"].with_user(officer)
        for lines in (pay, both):
            with self.subTest(len(lines)), self.assertRaisesRegex(UserError, "your own pay"), self.cr.savepoint():
                Wizard.create({"line_ids": [(6, 0, lines.ids)], "reason": "Made up"}).action_confirm()
        self.assertEqual(set(both.mapped("gap_state")), {"open"})
        self._pay(run, other).with_user(officer).action_his_justify(reason="Made up")
        colleague = officer.copy({"login": "fa.colleague@his.test"})
        pay.with_user(colleague).action_his_justify(reason="Made up")
        self.assertEqual((pay.gap_state, run.state), ("justified", "justified"))

    def test_pay_files_change_only_through_the_buttons(self):
        run = self._run()
        Attachment = self.env["ir.attachment"]
        fake = Attachment.sudo().create({"name": "t.pdf", "raw": b"%PDF", "res_model": run._name, "res_id": run.id})
        hr_run = run.with_user(self.users["hr"])
        for vals in ({"table_pdf_id": fake.id}, {"table_xlsx_id": fake.id}, {"piece_ids": [(6, 0, fake.ids)]}):
            with self.subTest(vals), self.assertRaisesRegex(AccessError, "through its buttons"):
                hr_run.write(vals)
        run.sudo().table_pdf_id = fake
        hr_fake = fake.with_user(self.users["hr"])
        with self.assertRaisesRegex(AccessError, "sent to Finance"):
            hr_fake.write({"raw": b"%PDF other"})
        with self.assertRaisesRegex(AccessError, "sent to Finance"):
            hr_fake.unlink()
        note = Attachment.with_user(self.users["hr"]).create(
            {"name": "note.txt", "raw": b"x", "res_model": run._name, "res_id": run.id}
        )
        note.write({"raw": b"y"})
        note.unlink()

    def test_personal_defaults_do_not_reach_the_pay(self):
        """Anyone may store a default for themselves; none of them fills what Odoo leaves out."""
        Default = self.env["ir.default"].with_user(self.users["hr"])
        Default.set("his.acad.pay.line", "amount", 5_000_000, user_id=True)
        Default.set("his.acad.pay.line", "gap_state", "justified", user_id=True)
        Default.set("his.acad.step", "date", "2020-01-01 08:00:00", user_id=True)
        Default.set("ir.attachment", "raw", "other", user_id=True)
        defaults = self.env["ir.default"].with_user(self.users["hr"])
        self.assertFalse(defaults._get_model_defaults("his.acad.pay.line"))
        self.assertNotIn("raw", defaults._get_model_defaults("ir.attachment"))
        line = self._paid_line()
        run = self._run()
        run.with_user(self.users["hr"]).action_his_collect()
        self.assertNotEqual(self._pay(run, line).sudo().amount, 5_000_000)
        self.assertGreater(run.his_step_ids[:1].date.year, 2020)

    def test_the_bin_of_the_chatter_keeps_the_pay_files(self):
        run = self._run()
        fake = (
            self.env["ir.attachment"]
            .sudo()
            .create({"name": "t.pdf", "raw": b"%PDF", "res_model": run._name, "res_id": run.id})
        )
        run.sudo().table_pdf_id = fake
        with self.assertRaisesRegex(AccessError, "sent to Finance"):
            fake.with_user(self.users["hr"]).sudo()._delete_and_notify()
        self.assertTrue(fake.exists())
