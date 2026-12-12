import base64
import re

from odoo.tests import HttpCase, tagged

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin

PDF = b"%PDF-1.4\n% teacher piece\n"


@tagged("post_install", "-at_install")
class TestPortal(ContractMixin, InterviewMixin, HisAcadCase, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()
        cls.mine = cls._teacher("Portal Teacher", "portal.teacher@example.dz")
        cls.other = cls._teacher("Other Teacher", "other.teacher@example.dz")

    @classmethod
    def _teacher(cls, name, email):
        person = (
            cls.env["his.person"]
            .sudo()
            .create({"name": name, "type_personne": "enseignant", "rang_academique": "MCA", "email": email})
        )
        sheet = (
            cls.env["his.acad.sheet"]
            .sudo()
            .create(
                {
                    "person_id": person.id,
                    "semester_id": cls.semester.id,
                    "line_ids": [
                        (0, 0, {"module_id": cls.mod_a.id, "mode": "classroom", "hours_lecture": 1.5, "weeks": 12})
                    ],
                }
            )
        )
        sheet.state = "sent"
        contract = cls.env["his.acad.contract"].sudo()._his_from_lines(sheet.line_ids)
        contract.state = "generated"
        cls.env["ir.attachment"].sudo().create(
            {
                "name": f"hr04_{name}.pdf",
                "datas": base64.b64encode(b"%PDF-1.4 contract"),
                "res_model": contract._name,
                "res_id": contract.id,
                "mimetype": "application/pdf",
            }
        )
        contract.action_send()
        user = person.partner_id.user_ids
        user.password = f"Teach-{name.split()[0]}-2026"
        return contract

    def _login(self, contract=None):
        contract = contract or self.mine
        user = contract.person_id.partner_id.user_ids
        self.authenticate(user.login, f"Teach-{contract.person_id.name.split()[0]}-2026")

    def _piece(self, contract, key="cv"):
        doc_type = self.env.ref(f"his_hr_academic.doc_type_acad_{key}")
        return contract.employee_id.sudo().his_document_ids.filtered(lambda d: d.type_id == doc_type)

    def _post_piece(self, doc, content=PDF, filename="cv.pdf"):
        page = self.url_open("/my/teaching")
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        return self.url_open(
            f"/my/teaching/piece/{doc.id}",
            data={"csrf_token": csrf},
            files={"file": (filename, content, "application/octet-stream")},
        )

    def test_portal_lists_own_sheets_contracts_pieces(self):
        self._login()
        page = self.url_open("/my/teaching")
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.mine.name, page.text)
        self.assertIn(self.mod_a.name, page.text)
        self.assertIn(self._piece(self.mine).type_id.name, page.text)
        self.assertNotIn(self.other.name, page.text)

    def test_portal_home_counts_teaching(self):
        self._login()
        counters = self.make_jsonrpc_request("/my/counters", {"counters": ["teaching_count"]})
        self.assertGreater(counters["teaching_count"], 0)

    def test_portal_upload_marks_uploaded(self):
        self._login()
        doc = self._piece(self.mine)
        response = self._post_piece(doc)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(doc.state, "uploaded")
        self.assertEqual(base64.b64decode(doc.file), PDF)
        self.assertTrue(self.mine.activity_ids.filtered(lambda a: a.user_id == self.users["hr"]))

    def test_portal_other_teacher_refused(self):
        self._login()
        doc = self._piece(self.other)
        response = self._post_piece(doc)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(doc.state, "missing")
        self.assertEqual(self.url_open(f"/my/teaching/contract/{self.other.id}/pdf").status_code, 404)

    def test_portal_bad_file_refused(self):
        self._login()
        doc = self._piece(self.mine)
        self._post_piece(doc, content=b"MZ\x90\x00 not a document", filename="cv.pdf")
        self._post_piece(doc, content=b"%PDF" + b"0" * (5 * 1024 * 1024 + 1), filename="big.pdf")
        self.assertEqual(doc.state, "missing")
        self.assertFalse(doc.file)

    def test_portal_accepted_piece_not_replaced(self):
        self._login()
        doc = self._piece(self.mine, "photo")
        doc.sudo().write({"file": base64.b64encode(b"\x89PNG\r\n\x1a\nold"), "file_name": "p.png", "state": "accepted"})
        self.assertEqual(self._post_piece(doc).status_code, 404)
        self.assertEqual(doc.state, "accepted")

    def test_portal_contract_pdf_only_when_generated(self):
        self._login()
        response = self.url_open(f"/my/teaching/contract/{self.mine.id}/pdf")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.mine.sudo().state = "checked"
        self.assertEqual(self.url_open(f"/my/teaching/contract/{self.mine.id}/pdf").status_code, 404)

    def test_portal_needs_a_login(self):
        response = self.url_open("/my/teaching", allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))
        self.assertIn("/web/login", response.headers["Location"])
