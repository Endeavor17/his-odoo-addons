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
        sheet.state = "accepted"
        contract = cls.env["his.acad.contract"].sudo()._his_from_lines(sheet.line_ids)
        contract.state = "checked"
        contract.pdf_id = (
            cls.env["ir.attachment"]
            .sudo()
            .create(
                {
                    "name": f"hr04_{name}.pdf",
                    "datas": base64.b64encode(b"%PDF-1.4 contract"),
                    "res_model": contract._name,
                    "res_id": contract.id,
                    "mimetype": "application/pdf",
                }
            )
        )
        contract.action_send()
        user = person.partner_id.user_ids
        user.password = f"Teach-{name.split()[0]}-2026"
        return contract

    def _login(self, contract=None):
        contract = contract or self.mine
        user = contract.person_id.partner_id.user_ids
        self.authenticate(user.login, f"Teach-{contract.person_id.name.split()[0]}-2026")

    def _piece(self, contract, key="id_card"):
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

    def _todo(self):
        """The text of the "To do" block (empty when there is none)."""
        page = self.url_open("/my/teaching").text
        block = re.search(r'<section class="his-card o_his_todo">.*?</section>', page, re.S)
        return block.group(0) if block else ""

    def test_portal_todo_holds_only_what_the_teacher_must_do(self):
        self._login()
        missing, rejected, accepted = (
            self._piece(self.mine),
            self._piece(self.mine, "photo"),
            self._piece(self.mine, "bank"),
        )
        png = {"file": base64.b64encode(b"\x89PNG\r\n\x1a\nold"), "file_name": "p.png"}
        rejected.sudo().write({**png, "state": "rejected", "reject_reason": "Too dark"})
        accepted.sudo().write({**png, "state": "accepted"})
        todo = self._todo()
        self.assertIn(f'action="/my/teaching/piece/{missing.id}"', todo)
        self.assertIn(f'action="/my/teaching/piece/{rejected.id}"', todo)
        self.assertIn("Too dark", todo)
        self.assertNotIn(accepted.type_id.name, todo)
        pieces = self.mine.employee_id.sudo().his_document_ids.filtered("type_id.his_academic")
        pieces.write({**png, "state": "accepted"})
        self.assertFalse(self._todo(), "nothing to do: no block")

    def test_portal_offer_to_answer_is_in_todo(self):
        sheet = self._sheet(self.mine.person_id, modules=[self.mod_b])
        sheet.write({"state": "draft", "source": "renewal"})
        self._send_offer(sheet)
        self._login()
        self.assertIn(f"/his/acad/offer/{sheet.sudo().offer_token}", self._todo())
        sheet.sudo()._his_answer(True)
        self.assertNotIn("/his/acad/offer/", self._todo())

    def test_portal_follows_the_teachers_language(self):
        # The website takes the language from the frontend_lang cookie first: a teacher who
        # opened the public site in English still gets the portal in their own language.
        self.env["res.lang"]._activate_lang("fr_FR")
        self.env.ref("base.module_his_hr_academic")._update_translations(["fr_FR"])
        if "website" in self.env:
            website = self.env["website"].get_current_website()
            website.language_ids |= self.env.ref("base.lang_fr")
        user = self.mine.person_id.partner_id.user_ids
        user.sudo().lang = "fr_FR"
        self._login(self.mine)
        self.opener.cookies.set("frontend_lang", "en_US")
        page = self.url_open("/my/teaching")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Mes contrats", page.text)
        self.assertIn("fr_FR", [c.value for c in self.opener.cookies if c.name == "frontend_lang"])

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

    def test_portal_contract_pdf_ignores_chatter_attachments(self):
        self.mine.sudo().message_post(
            body="internal",
            message_type="comment",
            subtype_xmlid="mail.mt_note",
            attachments=[("internal.pdf", b"%PDF-INTERNAL NOTE")],
        )
        self._login()
        response = self.url_open(f"/my/teaching/contract/{self.mine.id}/pdf")
        self.assertEqual(response.content, b"%PDF-1.4 contract")

    def test_portal_piece_extension_must_match_content(self):
        self._login()
        doc = self._piece(self.mine)
        self._post_piece(doc, content=b"%PDF\n<script>alert(1)</script>", filename="cv.hta")
        self.assertEqual(doc.state, "missing")
        self._post_piece(doc, content=PDF, filename="mon cv\u202e.pdf")
        self.assertEqual(doc.state, "uploaded")
        self.assertTrue(doc.file_name.endswith(".pdf"))
        self.assertNotIn("\u202e", doc.file_name)

    def test_portal_staff_with_linked_user_sees_contract(self):
        staff = self.env["hr.employee"].create(
            {"name": "Staff Teaching", "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_cdi").id}
        )
        staff.person_id.sudo().write(
            {"type_personne": "enseignant", "rang_academique": "MAA", "email": "staff.t@example.dz"}
        )
        user = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Staff Teaching",
                    "login": "staff.t@his.test",
                    "password": "Staff-Teach-2026",
                    "group_ids": [(6, 0, self.env.ref("base.group_user").ids)],
                }
            )
        )
        staff.user_id = user
        sheet = (
            self.env["his.acad.sheet"]
            .sudo()
            .create(
                {
                    "person_id": staff.person_id.id,
                    "semester_id": self.semester.id,
                    "line_ids": [
                        (0, 0, {"module_id": self.mod_a.id, "mode": "classroom", "hours_lecture": 1.5, "weeks": 12})
                    ],
                }
            )
        )
        sheet.state = "accepted"
        contract = self.env["his.acad.contract"].sudo()._his_from_lines(sheet.line_ids)
        contract.state = "checked"
        contract.action_send()
        self.assertEqual(
            contract.person_id.partner_id.with_context(active_test=False).user_ids - user,
            self.env["res.users"],
            "no second (portal) account for a staff member who teaches",
        )
        self.authenticate("staff.t@his.test", "Staff-Teach-2026")
        self.assertIn(contract.name, self.url_open("/my/teaching").text)

    def test_portal_upload_without_a_file_part(self):
        self._login()
        doc = self._piece(self.mine)
        page = self.url_open("/my/teaching")
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        response = self.url_open(f"/my/teaching/piece/{doc.id}", data={"csrf_token": csrf, "file": "not a file"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(doc.state, "missing")

    def test_portal_upload_refused_when_contract_cancelled(self):
        self._login()
        doc = self._piece(self.mine)
        page = self.url_open("/my/teaching")
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        self.mine.sudo().state = "cancelled"
        response = self.url_open(
            f"/my/teaching/piece/{doc.id}",
            data={"csrf_token": csrf},
            files={"file": ("cv.pdf", PDF, "application/pdf")},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(doc.state, "missing")

    def test_portal_rejected_piece_resent_tells_faculty_affairs(self):
        self._login()
        doc = self._piece(self.mine)
        doc.sudo().write(
            {"file": base64.b64encode(PDF), "file_name": "cv.pdf", "state": "rejected", "reject_reason": "Old"}
        )
        self.mine.sudo().state = "convened"
        self.mine.activity_ids.unlink()
        self._post_piece(doc)
        self.assertEqual(doc.state, "uploaded")
        self.assertTrue(self.mine.activity_ids.filtered(lambda a: a.user_id == self.users["hr"]))

    def test_portal_contract_hidden_until_sent(self):
        self._login()
        self.mine.sudo().state = "checked"
        self.assertEqual(self.url_open(f"/my/teaching/contract/{self.mine.id}/pdf").status_code, 404)
        self.assertNotIn(self.mine.name, self.url_open("/my/teaching").text)

    def test_contract_listed_before_print_download_after(self):
        """Spec 2026-12-17: the teacher sees the contract from the request for documents, and
        downloads it once it is printed."""
        self._login()
        pdf = self.mine.sudo().pdf_id
        self.mine.sudo().write({"state": "documents", "pdf_id": False})
        page = self.url_open("/my/teaching").text
        self.assertIn(self.mine.name, page)
        self.assertNotIn(f"/my/teaching/contract/{self.mine.id}/pdf", page)
        self.assertEqual(self.url_open(f"/my/teaching/contract/{self.mine.id}/pdf").status_code, 404)
        self.mine.sudo().write({"state": "generated", "pdf_id": pdf.id})
        self.assertIn(f"/my/teaching/contract/{self.mine.id}/pdf", self.url_open("/my/teaching").text)
        self.assertEqual(self.url_open(f"/my/teaching/contract/{self.mine.id}/pdf").status_code, 200)

    def test_portal_own_staff_document_refused(self):
        self._login()
        staff_type = self.env["his.hr.document.type"].create({"name": "Staff only piece (portal)"})
        doc = self.env["his.hr.document"].create({"employee_id": self.mine.employee_id.id, "type_id": staff_type.id})
        self.assertEqual(self._post_piece(doc).status_code, 404)

    def test_portal_needs_a_login(self):
        response = self.url_open("/my/teaching", allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))
        self.assertIn("/web/login", response.headers["Location"])

    def _paid(self, *states):
        run = self.env["his.acad.pay.run"].sudo().create({"semester_id": self.semester.id})
        run.state = "sent_finance"
        for state in states:
            self.env["his.acad.pay.line"].sudo().create(
                {
                    "run_id": run.id,
                    "person_id": self.mine.person_id.id,
                    "contract_id": self.mine.id,
                    "kind": "teaching",
                    "amount": 12345.67,
                    "payment_state": state,
                }
            )
        return run

    def test_portal_status_is_worst_of_lines(self):
        self.assertFalse(self.mine.his_payment_state, "nothing sent to Finance: no status")
        self._paid("paid", "ongoing")
        self.mine.invalidate_recordset()
        self.assertEqual(self.mine.his_payment_state, "ongoing")

    def test_portal_shows_payment_status_not_amounts_of_others(self):
        self._paid("paid")
        self._login()
        page = self.url_open("/my/teaching").text
        self.assertIn("Paid", page)
        self.assertNotIn("12345", page)
        self.assertNotIn("12 345", page)
        self.assertNotIn(self.other.name, page)
