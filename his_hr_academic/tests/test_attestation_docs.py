import base64
import io
import zipfile
from xml.sax.saxutils import escape

from odoo.exceptions import AccessError, UserError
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

    def _files(self, attestation):
        return self.env["ir.attachment"].search(
            [("res_model", "=", "his.acad.attestation"), ("res_id", "=", attestation.id)]
        )

    def test_regenerate_replaces_its_own_files_only(self):
        attestation = self._attested(missions=False, name="Misspelt Teacher")
        old = self._files(attestation)
        attestation.message_post(body="Marked up", attachments=[(attestation.pdf_id.name, b"%PDF-1.4 notes")])
        upload = self._files(attestation) - old
        attestation.person_id.sudo().name = "Renamed Teacher"
        attestation.action_to_complete(reason="Name misspelt")
        attestation.action_regenerate()
        files = self._files(attestation)
        self.assertFalse(old & files, "the previous generated files go")
        self.assertIn(upload, files, "a file posted in the chatter stays")
        self.assertEqual(len(files - upload), 2)
        self.assertEqual(attestation.pdf_id.name, f"attestation_Renamed Teacher_{YEAR}.pdf")

    def test_checked_files_show_the_rows_added_by_hand(self):
        attestation = self._attested(missions=False, name="Late Jury")
        attestation.write(
            {"line_ids": [(0, 0, {"kind": "mission", "mission_kind": "jury_master", "role": "examiner", "count": 4})]}
        )
        label = attestation.mission_line_ids.kind_label
        attestation.action_check()
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(attestation.docx_id.datas))) as word:
            text = word.read("word/document.xml").decode()
        self.assertIn(escape(label, {"'": "&apos;"}), text, "the signed paper carries the row added by hand")

    def test_bulk_generation_renders_files_later(self):
        for name in ("Bulk One", "Bulk Two"):
            self._signed(self._person(name=name))
        attestations = self._generate()
        self.assertEqual(len(attestations), 2)
        self.assertEqual(attestations.mapped("files_pending"), [True, True])
        self.assertFalse(attestations.pdf_id, "no LibreOffice run inside the request")
        with self.assertRaises(UserError):
            attestations[:1].action_check()
        self.env["his.acad.attestation"]._cron_his_render_files()
        self.assertEqual(attestations.mapped("files_pending"), [False, False])
        self.assertEqual(len(attestations.pdf_id), 2)
        attestations[:1].action_check()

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
