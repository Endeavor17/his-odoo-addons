import base64
import io
import zipfile

from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tools.misc import file_path
from odoo.tools.safe_eval import safe_eval

from .common import HisAcadCase
from .test_attestation import AttestationMixin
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

    def _attested(self, name="Amina Benali"):
        person = self._person(name=name)
        person.nom_arabe = TEACHER_AR
        self._signed(person)
        return self._generate(person)

    def _file_name(self, attestation, teacher):
        return f"attestation_{teacher}_{attestation.name.replace('/', '-')}.pdf"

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
        self.assertEqual(pdf.name, self._file_name(attestation, "Amina Benali"))
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(docx.datas))) as word:
            self.assertIn(TEACHER_AR, word.read("word/document.xml").decode())
        attestation.action_regenerate()
        again = self.env["ir.attachment"].search(
            [("res_model", "=", "his.acad.attestation"), ("res_id", "=", attestation.id)]
        )
        self.assertEqual(len(again), 2, "regenerating replaces the files")
        self.assertNotEqual(attestation.pdf_id, pdf)

    def _files(self, attestation):
        return self.env["ir.attachment"].search(
            [("res_model", "=", "his.acad.attestation"), ("res_id", "=", attestation.id)]
        )

    def test_regenerate_replaces_its_own_files_only(self):
        attestation = self._attested(name="Misspelt Teacher")
        old = self._files(attestation)
        attestation.message_post(body="Marked up", attachments=[(attestation.pdf_id.name, b"%PDF-1.4 notes")])
        upload = self._files(attestation) - old
        attestation.person_id.sudo().name = "Renamed Teacher"
        attestation.action_regenerate()
        files = self._files(attestation)
        self.assertFalse(old & files, "the previous generated files go")
        self.assertIn(upload, files, "a file posted in the chatter stays")
        self.assertEqual(len(files - upload), 2)
        self.assertEqual(attestation.pdf_id.name, self._file_name(attestation, "Renamed Teacher"))

    def test_checked_files_show_the_rows_added_by_hand(self):
        attestation = self._attested(name="Long Teacher")
        attestation.write(
            {
                "line_ids": [
                    (0, 0, {"text_module": "Mécanique 1", "text_level": "السنة 1 ليسانس", "text_year": "2019-2020"})
                ]
            }
        )
        attestation.action_check()
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(attestation.docx_id.datas))) as word:
            text = word.read("word/document.xml").decode()
        self.assertIn("Mécanique 1", text, "the signed paper carries the row added by hand")

    def test_generated_odt_shows_the_fields(self):
        attestation = self._attested()
        xml = self._odt(attestation)
        for text in (
            TEACHER_AR,
            "04/05/1980",
            attestation.grade_label_ar,
            "السنة 1 ليسانس",
            "\u20662025-2026\u2069",
            self.mod_a.name,
            "شهادة تدريس",
            "المدير البيداغوجي",
            "بطلب من المعني",
            "المعهد العالي للعلوم",
        ):
            self.assertIn(text, xml)
        for text in ("Heures", "Total", "ATTESTATION", "Présentiel", "Mission"):
            self.assertNotIn(text, xml)
        self.assertNotIn("<text:user-field-get", xml, "every field is filled")

    def test_template_carries_the_letterhead(self):
        path = file_path("his_hr_academic/report/acad_attestation.odt")
        with zipfile.ZipFile(path) as odt:
            self.assertIn("Pictures/lh_first.jpg", odt.namelist())
            self.assertIn('style:name="First_20_Page"', odt.read("styles.xml").decode())

    def test_attestation_print_needs_the_groups(self):
        attestation = self._attested()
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
