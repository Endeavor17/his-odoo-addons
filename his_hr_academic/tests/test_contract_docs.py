import base64
import io
import re
import zipfile

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools.misc import file_path
from odoo.tools.safe_eval import safe_eval

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin

TEACHER_AR = "عبد القادر بن علي"


@tagged("post_install", "-at_install")
class TestContractDocs(ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()
        cls.env.company.write(
            {
                "his_name_ar": "المعهد العالي للعلوم",
                "his_accreditation_number": "1951",
                "his_accreditation_date": "2019-11-26",
            }
        )
        role = cls.env.ref("his_hr_academic.role_acad_director")
        job = cls.env["hr.job"].create({"name": "Academic Affairs Director (test)"})
        job.sudo().role_ids = [(4, role.id)]
        cls.env["hr.employee"].create({"name": "Directeur Test", "job_id": job.id})

    def _checked(self, modes=("flipped",), modules=None):
        person = self._person(name=TEACHER_AR)
        contract = self._make(self._sheet(person, modes=modes, modules=modules or [self.mod_flp]))
        contract.with_user(self.users["hr"]).write({"home_university": "Université d'Alger 1"})
        contract.with_user(self.users["hr"]).action_check()
        contract.sudo().state = "complete"  # spec 2026-12-17: printed once the file is complete
        return contract

    def _attachments(self, contract):
        return self.env["ir.attachment"].search(
            [("res_model", "=", "his.acad.contract"), ("res_id", "=", contract.id)], order="name"
        )

    def test_generate_attaches_pdf_and_docx(self):
        contract = self._checked()
        contract.with_user(self.users["hr"]).action_generate()
        self.assertEqual(contract.state, "generated")
        docx, pdf = self._attachments(contract)
        self.assertTrue(base64.b64decode(pdf.datas).startswith(b"%PDF"))
        self.assertTrue(pdf.name.startswith(f"hr05_{TEACHER_AR}_") and pdf.name.endswith(".pdf"))
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(docx.datas))) as word:
            self.assertIn(TEACHER_AR, word.read("word/document.xml").decode())
        self.assertIn("Contract generated", contract.sudo().his_step_ids.mapped("step"))

    def test_generated_odt_shows_the_fields(self):
        for kind, modes, modules in (
            ("hr04", ("classroom",), [self.mod_a]),
            ("hr05", ("flipped",), [self.mod_flp]),
        ):
            contract = self._checked(modes=modes, modules=modules)
            self.assertEqual(contract.kind, kind)
            odt = self.env["ir.actions.report"]._his_render_py3o_as(
                f"his_hr_academic.report_acad_contract_{kind}", contract.ids, "odt"
            )
            with zipfile.ZipFile(io.BytesIO(odt)) as rendered:
                xml = rendered.read("content.xml").decode()
            for text in (TEACHER_AR, self.mod_a.name if kind == "hr04" else self.mod_flp.name, "1951", "26/11/2019"):
                self.assertIn(text, xml)
            self.assertIn("Directeur Test", xml)
            self.assertIn("Université d'Alger 1", xml)
            self.assertIn(contract.total_amount_label, xml)
            self.assertNotIn("<text:user-field-get", xml, "every field is filled")

    def _hr04(self):
        contract = self._checked(modes=("classroom", "classroom"), modules=[self.mod_a, self.mod_b])
        first, second = contract.line_ids.sorted("id")
        first.sudo().write({"hours_lecture": 3, "hours_td": 1.5, "hours_tp": 0, "weeks": 14})
        second.sudo().write({"hours_lecture": 1.5, "hours_td": 0, "hours_tp": 1.5, "weeks": 14})
        return contract

    def test_hr04_labels(self):
        contract = self._hr04()
        self.assertEqual(contract.kind, "hr04")
        self.assertEqual(
            (
                contract.weekly_total_label,
                contract.weekly_lecture_label,
                contract.weekly_td_label,
                contract.weekly_tp_label,
                contract.semester_hours_label,
            ),
            ("7.5", "4.5", "1.5", "1.5", "105"),
        )
        # Each (often French) name isolated, so two of them keep their order in the Arabic sentence.
        self.assertEqual(contract.modules_label, f"\u2068{self.mod_a.name}\u2069، \u2068{self.mod_b.name}\u2069")

    def test_hr04_odt_has_the_real_articles(self):
        contract = self._hr04()
        odt = self.env["ir.actions.report"]._his_render_py3o_as(
            "his_hr_academic.report_acad_contract_hr04", contract.ids, "odt"
        )
        with zipfile.ZipFile(io.BytesIO(odt)) as rendered:
            xml = rendered.read("content.xml").decode()
        for text in (
            "المادة 9",
            "مستشير",
            "03 أسابيع بعد نهاية فترة الامتحانات",
            "الأحكام التنظيمية الخاصة",
            "القانون الداخلي للأستاذ",
            "بصمة الأصبع",
            self.mod_b.name,
            ">105<",
            contract.line_ids[:1].rate_label,  # the fees detail the real paper leaves to HR-03
            "سعر الساعة",
        ):
            self.assertIn(text, xml)
        self.assertNotIn("<text:user-field-get", xml, "every field is filled")

    def test_outgoing_templates_carry_the_letterhead(self):
        for name in ("acad_contract_hr04", "acad_contract_hr05", "acad_contract_hr06", "acad_sheet"):
            with zipfile.ZipFile(file_path(f"his_hr_academic/report/{name}.odt")) as odt:
                self.assertIn("Pictures/lh_first.jpg", odt.namelist(), name)
                # The letterhead page is A4 portrait, 17.4 cm of text: no table may run off it.
                widths = re.findall(r'style:width="([0-9.]+)cm"', odt.read("content.xml").decode())
                self.assertTrue(widths and max(map(float, widths)) <= 17.4, (name, widths))
        with zipfile.ZipFile(file_path("his_hr_academic/report/acad_pay_table.odt")) as odt:
            self.assertNotIn("Pictures/lh_first.jpg", odt.namelist(), "the pay table to Finance stays plain")

    def test_generate_refuses_zero_rate_line(self):
        contract = self._checked()
        contract.line_ids.sudo().hourly_rate = 0
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).action_generate()

    def test_generated_contract_labels_follow_the_render_language(self):
        contract = self._checked()
        _depends, context = contract._fields["grade_label"].get_depends(contract)
        self.assertIn("lang", context, "labels computed in one language are not reused in another")

    def test_programme_head_cannot_read_contract_files(self):
        contract = self._checked()
        contract.with_user(self.users["hr"]).action_generate()
        files = self._attachments(contract)
        with self.assertRaises(AccessError):
            files.with_user(self.users["pedagogy"]).read(["datas"])
        self.assertTrue(files.with_user(self.users["director"]).read(["name"]))

    def test_cancel_supersedes_pending_writeback(self):
        contract = self._checked()
        contract.line_ids.sudo().flp_key = "C99-002"
        contract.with_user(self.users["hr"]).action_generate()
        self._reason(contract, "action_cancel", "Course dropped", self.users["hr"])
        queued = self.env["his.acad.writeback"].search([("row_key", "=", "C99-002")])
        self.assertEqual(queued.state, "superseded")

    def test_flipped_contract_hours_match_amount_base(self):
        contract = self._checked()
        line = contract.line_ids
        line.sudo().hours_td = 1.5
        self.assertEqual(line.hours_label, "%g" % (line.hours_lecture * line.weeks))

    def test_amendment_unsigned_main_prints_blank_date(self):
        person = self._person(name="Unsigned main")
        self._make(self._sheet(person, modes=("classroom", "flipped"), modules=[self.mod_a, self.mod_flp]))
        _main, amendment = self._contracts(person)
        self.assertEqual(amendment.parent_date_label, "_ _/_ _/_ _ _ _")

    def test_amendment_cites_main_contract_date(self):
        person = self._person(name=TEACHER_AR)
        self._make(self._sheet(person, modes=("classroom", "flipped"), modules=[self.mod_a, self.mod_flp]))
        main, amendment = self._contracts(person)
        main.sudo().date_signed = "2027-02-20"
        self.assertEqual(amendment.parent_date_label, "20/02/2027")
        self.assertEqual(amendment.parent_kind_label, "عقد التدريس")
        self.assertEqual(amendment.annex_label, "الملحق 01")
        odt = self.env["ir.actions.report"]._his_render_py3o_as(
            "his_hr_academic.report_acad_contract_hr06", amendment.ids, "odt"
        )
        with zipfile.ZipFile(io.BytesIO(odt)) as rendered:
            self.assertIn("20/02/2027", rendered.read("content.xml").decode())

    def test_contract_print_needs_the_groups(self):
        contract = self._checked()
        portal = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Teacher portal",
                    "login": "teacher.portal@his.test",
                    "group_ids": [(6, 0, self.env.ref("base.group_portal").ids)],
                }
            )
        )
        for user in (self.plain, self.users["pedagogy"], self.users["campus"], portal):
            with self.assertRaises(AccessError):
                self.env["ir.actions.report"].with_user(user)._render_py3o(
                    "his_hr_academic.report_acad_contract_hr05", contract.ids
                )
        for key in ("hr", "director"):
            pdf, _type = (
                self.env["ir.actions.report"]
                .with_user(self.users[key])
                ._render_py3o("his_hr_academic.report_acad_contract_hr05", contract.ids)
            )
            self.assertTrue(pdf.startswith(b"%PDF"))

    def test_generate_queues_contract_writeback(self):
        contract = self._checked()
        contract.line_ids.sudo().flp_key = "C99-001"
        contract.with_user(self.users["hr"]).action_generate()
        queued = self.env["his.acad.writeback"].search([("row_key", "=", "C99-001")])
        self.assertEqual(
            (queued.column, queued.value, queued.state), ("contract", "عقد التدريس بمنهجية الصف المعكوس", "pending")
        )
        classroom = self._checked(modes=("classroom",), modules=[self.mod_a])
        before = self.env["his.acad.writeback"].search_count([])
        classroom.with_user(self.users["hr"]).action_generate()
        self.assertEqual(self.env["his.acad.writeback"].search_count([]), before)

    def test_generate_by_faculty_affairs_from_complete_only(self):
        contract = self._make(self._sheet(self._person()))
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).action_generate()
        contract.with_user(self.users["hr"]).action_check()
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).action_generate()
        contract.sudo().state = "complete"
        for user in (self.users["pedagogy"], self.users["director"]):
            with self.assertRaises(AccessError):
                contract.with_user(user).action_generate()
        contract.with_user(self.users["hr"]).action_generate()
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).write({"home_university": "Other"})

    def test_faculty_affairs_downloads_academic_templates(self):
        action = self.env.ref("his_hr_academic.action_his_acad_templates")
        reports = self.env["ir.actions.report"].with_user(self.users["hr"]).search(safe_eval(action.domain))
        self.assertEqual(len(reports), 6)
        self.assertTrue(reports.filtered(lambda r: r.report_name.endswith("hr05")).his_template_file)
        self.assertTrue(reports.filtered(lambda r: r.report_name == "his_hr_academic.acad_pay_table").his_template_file)
        with self.assertRaises(AccessError):
            reports[:1].with_user(self.users["hr"]).action_his_reset_template()
