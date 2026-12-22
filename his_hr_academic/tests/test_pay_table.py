import base64
import io

import openpyxl
from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin
from .test_pay_run import PayMixin


@tagged("post_install", "-at_install")
class TestPayTable(PayMixin, ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()
        # These tests walk the gap / justify flow: the "hold" setting (the default is now pro rata).
        cls.env.company.his_acad_short_progress = "hold"

    def _ready_run(self):
        line = self._paid_line()
        self._attend(line, 1.0)
        return self._computed(), line

    def _accept(self, employee, *xmlids):
        for xmlid in xmlids:
            self.env["his.hr.document"].sudo().create(
                {
                    "employee_id": employee.id,
                    "type_id": self.env.ref(f"his_hr_academic.{xmlid}").id,
                    "file": base64.b64encode(b"%PDF-1.4 piece"),
                    "file_name": "piece.pdf",
                    "state": "accepted",
                }
            )

    def _agreement(self, contract, content=b"%PDF-1.4 agreement"):
        contract.with_user(self.users["hr"]).write(
            {"moustachir_scan": base64.b64encode(content), "moustachir_scan_name": "moustachir.pdf"}
        )

    def test_table_pdf_and_xlsx_attached(self):
        run, line = self._ready_run()
        run.with_user(self.users["hr"]).action_his_table()
        self.assertEqual(run.state, "table")
        self.assertTrue(base64.b64decode(run.table_pdf_id.datas).startswith(b"%PDF"))
        self.assertTrue(run.table_xlsx_id.name.endswith(".xlsx"))
        sheet = openpyxl.load_workbook(io.BytesIO(base64.b64decode(run.table_xlsx_id.datas))).active
        rows = list(sheet.iter_rows(values_only=True))
        self.assertEqual(rows[0][:3], ("Teacher", "Matricule", "Grade"))
        body = [r for r in rows[1:] if r[0] == line.sheet_id.person_id.name]
        self.assertEqual(len(body), 1)
        self.assertEqual(body[0][-1], 86400)
        self.assertIn(86400, rows[-1], "a total row closes the table")

    def test_pay_table_print_needs_the_groups(self):
        run, _line = self._ready_run()
        for user in (self.plain, self.users["pedagogy"], self.users["quality"], self.users["campus"]):
            with self.assertRaises(AccessError):
                self.env["ir.actions.report"].with_user(user)._render_py3o(
                    "his_hr_academic.report_acad_pay_table", run.ids
                )

    def test_attach_refuses_missing_papers(self):
        run, line = self._ready_run()
        run.with_user(self.users["hr"]).action_his_table()
        employee = line.contract_id.employee_id
        self._accept(employee, "doc_type_acad_id_card")
        with self.assertRaises(UserError) as caught:
            run.with_user(self.users["hr"]).action_his_attach()
        for word in (line.sheet_id.person_id.name, "crossed cheque", "Moustachir"):
            self.assertIn(word, str(caught.exception))
        self.assertNotIn("ID card", str(caught.exception))
        self._accept(employee, "doc_type_acad_bank")
        with self.assertRaisesRegex(UserError, "Moustachir"):
            run.with_user(self.users["hr"]).action_his_attach()
        self._agreement(line.contract_id)
        run.with_user(self.users["hr"]).action_his_attach()
        self.assertEqual((run.state, len(run.piece_ids)), ("attached", 3))
        self.assertEqual(set(run.piece_ids.mapped("res_model")), {"his.acad.pay.run"}, "Finance opens the copies")

    def test_one_agreement_per_teacher(self):
        line = self._paid_line(modes=("classroom", "flipped"), modules=[self.mod_a, self.mod_flp])
        main, amendment = line.contract_id.sorted("id")
        self._agreement(main)
        self.env.invalidate_all()
        self.assertEqual(base64.b64decode(amendment.with_user(self.users["hr"]).moustachir_scan), b"%PDF-1.4 agreement")
        self._agreement(amendment, b"%PDF-1.4 better scan")
        doc = main.employee_id.his_document_ids.filtered(
            lambda d: d.type_id == self.env.ref("his_hr_academic.doc_type_acad_moustachir")
        )
        self.assertEqual((len(doc), doc.state, doc.checked_by_id), (1, "accepted", self.users["hr"]))
        self.assertEqual(base64.b64decode(doc.file), b"%PDF-1.4 better scan")
        with self.assertRaises(UserError):
            main.with_user(self.users["hr"]).moustachir_scan = False
        self._accept(main.employee_id, "doc_type_acad_id_card", "doc_type_acad_bank")
        self._attend(line[:1], 1.0)
        line[1:].sudo().flp_done = True
        run = self._computed()
        run.with_user(self.users["hr"]).action_his_table()
        run.with_user(self.users["hr"]).action_his_attach()
        self.assertEqual(len(run.piece_ids), 3, "two contracts, one file per teacher")

    def test_agreement_saved_from_the_form(self):
        """The web client saves with bin_size: the file must reach the HR file all the same."""
        contract = self._paid_line().contract_id
        spec = {"moustachir_scan": {}, "moustachir_scan_name": {}}
        form = contract.with_user(self.users["hr"]).with_context(bin_size=True)
        for content in (b"%PDF-1.4 first", b"%PDF-1.4 second"):
            self.env.invalidate_all()
            data = {"moustachir_scan": base64.b64encode(content).decode(), "moustachir_scan_name": "s.pdf"}
            self.assertTrue(form.web_save(data, spec)[0]["moustachir_scan"], "shown at once on the form")
            self.env.invalidate_all()
            self.assertEqual(base64.b64decode(contract.moustachir_scan), content)
            self.assertEqual(contract.moustachir_scan_name, "s.pdf")

    def test_agreement_is_faculty_affairs_business(self):
        line = self._paid_line()
        contract = line.contract_id
        self._agreement(contract)
        self.assertNotIn(
            self.env.ref("his_hr_academic.doc_type_acad_moustachir"),
            contract._his_missing_pieces(),
            "never asked of the teacher",
        )
        self.assertNotIn("Moustachir", " ".join(contract.piece_ids.type_id.mapped("name")))
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            contract.with_user(self.users["director"]).read(["moustachir_scan"])
        with self.assertRaises(AccessError):
            contract.with_user(self.users["director"]).write({"moustachir_scan": base64.b64encode(b"x")})

    def test_attach_skips_staff_who_teach(self):
        staff = self._person("Enseignant salarie")
        employee = self.env["hr.employee"].sudo().create({"name": staff.name, "person_id": staff.id})
        line = self._paid_line(person=staff)
        self.assertEqual(line.contract_id.employee_id, employee)
        self._attend(line, 1.0)
        run = self._computed()
        run.with_user(self.users["hr"]).action_his_table()
        run.with_user(self.users["hr"]).action_his_attach()
        self.assertEqual((run.state, len(run.piece_ids)), ("attached", 0))

    def test_send_finance_creates_finance_todo(self):
        run, _line = self._ready_run()
        run.sudo().state = "attached"
        run.with_user(self.users["hr"]).action_his_send_finance()
        self.assertEqual((run.state, run.sent_on), ("sent_finance", fields.Date.today()))
        todo = self.env["mail.activity"].sudo().search([("res_model", "=", run._name), ("res_id", "=", run.id)])
        self.assertIn(self.users["finance"], todo.user_id)

    def test_payment_state_only_after_sent_finance(self):
        run, line = self._ready_run()
        pay = self._pay(run, line)
        with self.assertRaises(AccessError):
            pay.with_user(self.users["finance"]).action_his_payment("paid")
        run.sudo().state = "sent_finance"
        with self.assertRaises(AccessError):
            pay.with_user(self.users["hr"]).action_his_payment("paid")
        pay.with_user(self.users["finance"]).action_his_payment("ongoing")
        self.assertEqual(pay.payment_state, "ongoing")

    def _flp_pay(self):
        teacher = self._person("Enseignant FLP paie")
        flp = {
            "B": "FLP10N",
            "C": "Flipped module",
            "D": "MI",
            "G": "L1",
            "I": "AR",
            "J": "UEM",
            "K": "1.5",
            "O": "12",
            "W": teacher.name,
            "AC": "",
            "AR": "6",
            "AL": "TRUE",
            "AX": "TRUE",
        }
        self.semester.his_flp_current = True
        self.env["his.acad.import"].with_user(self.users["integration"]).submit(
            "flp", [{"key": "C99-070", "data": flp}]
        )
        lines = self.env["his.acad.sheet.line"].sudo().search([("flp_key", "=", "C99-070")])
        lines.contract_id.sudo().write({"state": "signed"})
        for sl in lines.filtered(lambda l: l.flp_annex == "02"):
            self._attend(sl, 1.0)
        run = self._computed()
        run.sudo().state = "sent_finance"
        return run, lines

    def test_paid_flp_line_queues_ba_value(self):
        run, lines = self._flp_pay()
        a01 = self._pay(run, lines.filtered(lambda l: l.flp_annex == "01"))
        a02 = self._pay(run, lines.filtered(lambda l: l.flp_annex == "02"))
        a01.with_user(self.users["finance"]).action_his_payment("ongoing")
        a02.with_user(self.users["finance"]).action_his_payment("paid")
        Queue = self.env["his.acad.writeback"].sudo()
        self.assertEqual(
            Queue.search([("row_key", "=", "C99-070"), ("column", "=", "payment_a1"), ("state", "=", "pending")]).value,
            "متواصلـة",
        )
        self.assertEqual(
            Queue.search([("row_key", "=", "C99-070"), ("column", "=", "payment_a2"), ("state", "=", "pending")]).value,
            "تم الدفع",
        )

    def test_paid_twice_one_writeback(self):
        run, lines = self._flp_pay()
        a02 = self._pay(run, lines.filtered(lambda l: l.flp_annex == "02")).with_user(self.users["finance"])
        a02.action_his_payment("paid")
        a02.action_his_payment("paid")
        self.assertEqual(
            self.env["his.acad.writeback"]
            .sudo()
            .search_count([("row_key", "=", "C99-070"), ("column", "=", "payment_a2")]),
            1,
        )

    def test_attendance_change_after_table_goes_to_review(self):
        line = self._paid_line()
        self.semester.his_acad_attendance_tab = "FALL 26 I COURSES TRACKING"
        row = {
            "tab": "FALL 26 I COURSES TRACKING",
            "A": "Classroom",
            "B": "L1-MI-G1-FR",
            "C": "Need module A",
            "D": line.sheet_id.person_id.name,
            "DW": "100%",
            "DY": "0",
        }
        Import = self.env["his.acad.import"].with_user(self.users["integration"])
        Import.submit("registrar_attendance", [{"key": "t1", "data": row}])
        run = self._computed()
        run.with_user(self.users["hr"]).action_his_table()
        Import.submit("registrar_attendance", [{"key": "t1", "data": {**row, "DW": "80%"}}])
        imp = self.env["his.acad.import"].sudo().search([("source", "=", "registrar_attendance"), ("key", "=", "t1")])
        self.assertEqual(imp.state, "review")
        self.assertEqual(line.att_progress, 1.0, "a pay table already generated is never changed silently")

    def test_xlsx_never_turns_a_name_into_a_formula(self):
        line = self._paid_line(person=self._person("=1+1"))
        self._attend(line, 1.0)
        run = self._computed()
        run.with_user(self.users["hr"]).action_his_table()
        sheet = openpyxl.load_workbook(io.BytesIO(base64.b64decode(run.table_xlsx_id.datas))).active
        cell = next(c for row in sheet.iter_rows() for c in row if c.value == "=1+1")
        self.assertEqual(cell.data_type, "s", "a name typed by an applicant stays text in Excel")

    # --- final review fixes -------------------------------------------------------------

    def test_table_collects_and_computes_again(self):
        run, _line = self._ready_run()
        late = self._paid_line(person=self._person("Enseignant tardif"))
        self._attend(late, 1.0)
        run.with_user(self.users["hr"]).action_his_table()
        pay = self._pay(run, late)
        self.assertEqual((run.state, pay.sudo().amount), ("table", 86400), "a late contract is in the table, computed")

    def test_table_lists_contracts_not_signed_yet(self):
        run, _line = self._ready_run()
        waiting = self._paid_line(person=self._person("Enseignant pas signe"), state="checked")
        run.with_user(self.users["hr"]).action_his_table()
        self.assertIn(waiting.sheet_id.person_id.name, " ".join(run.message_ids.mapped("body")))

    def test_two_collects_never_duplicate_a_line(self):
        run, line = self._ready_run()
        Line = self.env["his.acad.pay.line"].sudo()
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError), self.cr.savepoint():
            Line.create(
                {
                    "run_id": run.id,
                    "person_id": line.sheet_id.person_id.id,
                    "kind": "teaching",
                    "sheet_line_id": line.id,
                }
            )

    def test_negative_absence_hours_refused(self):
        settings = self.env["his.acad.pay.settings"].with_user(self.users["hr"]).create({"absence_hours": -1})
        with self.assertRaises(UserError):
            settings.action_save()

    def test_justify_dialog_changes_the_amount(self):
        line = self._paid_line()
        self._attend(line, 0.75)
        run = self._computed()
        pay = self._pay(run, line)
        self.env["his.acad.pay.justify.wizard"].with_user(self.users["hr"]).create(
            {"line_ids": [(6, 0, pay.ids)], "reason": "18 h taught", "change_amount": True, "amount": 64800}
        ).action_confirm()
        self.assertEqual((pay.gap_state, pay.sudo().amount), ("justified", 64800))
