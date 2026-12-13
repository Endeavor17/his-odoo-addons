import base64
import io
import zipfile
from xml.sax.saxutils import escape

from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tools.safe_eval import safe_eval

from .common import HisAcadCase
from .test_attestation import YEAR, AttestationMixin
from .test_contract import ContractMixin
from .test_interview import InterviewMixin

TEACHER_AR = "أمينة بن علي"


@tagged("post_install", "-at_install")
class TestAttestationDocs(AttestationMixin, ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._attestation_setup()
        cls.env.company.write({"his_name_ar": "المعهد العالي للعلوم", "city": "Alger"})

    def _attested(self, missions=True, name="Amina Benali"):
        person = self._person(name=name)
        person.nom_arabe = TEACHER_AR
        self._signed(person)
        if missions:
            self._confirmed_mission(person)
        return self._generate(person)

    def _odt(self, attestation):
        odt = self.env["ir.actions.report"]._his_render_py3o_as(
            "his_hr_academic.report_acad_attestation", attestation.ids, "odt"
        )
        with zipfile.ZipFile(io.BytesIO(odt)) as rendered:
            return rendered.read("content.xml").decode()

    def test_generate_attaches_pdf_and_docx(self):
        attestation = self._attested()
        files = self.env["ir.attachment"].search(
            [("res_model", "=", "his.acad.attestation"), ("res_id", "=", attestation.id)], order="name"
        )
        self.assertEqual(len(files), 2)
        docx, pdf = files
        self.assertEqual(attestation.pdf_id, pdf)
        self.assertTrue(base64.b64decode(pdf.datas).startswith(b"%PDF"))
        self.assertEqual(pdf.name, f"attestation_Amina Benali_{YEAR}.pdf")
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(docx.datas))) as word:
            self.assertIn(TEACHER_AR, word.read("word/document.xml").decode())
        attestation.action_to_complete(reason="Jury missing")
        attestation.action_regenerate()
        again = self.env["ir.attachment"].search(
            [("res_model", "=", "his.acad.attestation"), ("res_id", "=", attestation.id)]
        )
        self.assertEqual(len(again), 2, "regenerating replaces the files")
        self.assertNotEqual(attestation.pdf_id, pdf)

    def test_generated_odt_shows_the_fields(self):
        attestation = self._attested()
        xml = self._odt(attestation)
        for text in (
            "Amina Benali",
            TEACHER_AR,
            "المعهد العالي للعلوم",
            self.mod_a.code,
            attestation.name,
            "Alger",
            "Présentiel",
        ):
            self.assertIn(text, xml)
        self.assertIn(">24<", xml, "total hours")
        self.assertIn(escape(attestation.mission_line_ids.kind_label, {"'": "&apos;"}), xml)
        self.assertNotIn("<text:user-field-get", xml, "every field is filled")
        bare = self._attested(missions=False, name="Bare Teacher")
        self.assertNotIn("Mission", self._odt(bare), "no mission block without missions")

    def test_arabic_year_is_isolated(self):
        attestation = self._attested(missions=False)
        self.assertIn(f"⁦{YEAR}⁩", attestation.period_label_ar)
        self.assertIn(YEAR, attestation.period_label_fr)

    def test_attestation_print_needs_the_groups(self):
        attestation = self._attested(missions=False)
        for user in (self.plain, self.users["pedagogy"], self.users["quality"], self.users["finance"]):
            with self.assertRaises(AccessError):
                self.env["ir.actions.report"].with_user(user)._render_py3o(
                    "his_hr_academic.report_acad_attestation", attestation.ids
                )
        for key in ("hr", "director"):
            pdf, _type = (
                self.env["ir.actions.report"]
                .with_user(self.users[key])
                ._render_py3o("his_hr_academic.report_acad_attestation", attestation.ids)
            )
            self.assertTrue(pdf.startswith(b"%PDF"))

    def test_faculty_affairs_downloads_the_attestation_template(self):
        action = self.env.ref("his_hr_academic.action_his_acad_templates")
        reports = self.env["ir.actions.report"].with_user(self.users["hr"]).search(safe_eval(action.domain))
        attestation = reports.filtered(lambda r: r.report_name == "his_hr_academic.acad_attestation")
        self.assertTrue(attestation.his_template_file)
