import re
from datetime import timedelta

from odoo.tests import HttpCase, tagged

from .common import PDF, PNG, HisHiringCase


@tagged("post_install", "-at_install")
class TestHiringUpload(HttpCase, HisHiringCase):
    def setUp(self):
        super().setUp()
        self.hiring = self._hiring()
        self.url = "/his/hr/hiring/%s" % self.hiring.sudo().token
        self.docs = self.hiring.sudo().document_ids

    def _post(self, files):
        page = self.url_open(self.url)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        return self.url_open(self.url, data={"csrf_token": csrf}, files=files)

    def test_page_lists_missing(self):
        page = self.url_open(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Yasmine", page.text)
        self.assertNotIn("Recrue", page.text)
        for doc in self.docs:
            self.assertIn('name="doc_%s"' % doc.id, page.text)
        self.assertIn('name="photo"', page.text)

    def test_upload_pdf_marks_uploaded(self):
        doc = self.docs[0]
        page = self._post({"doc_%s" % doc.id: ("id.pdf", PDF, "application/pdf"), "photo": ("me.png", PNG)})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(doc.state, "uploaded")
        self.assertTrue(self.hiring.sudo().image_1920)

    def test_disguised_file_refused(self):
        doc = self.docs[0]
        exe = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff" + b"\x00" * 200
        page = self._post({"doc_%s" % doc.id: ("id.pdf", exe, "application/pdf")})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(doc.state, "missing")
        self.assertFalse(doc.file)
        self.assertIn("not accepted", page.text)

    def test_oversize_refused(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.upload_max_mb", 1)
        doc = self.docs[0]
        big = PDF + b"0" * (2 * 1024 * 1024)
        page = self._post({"doc_%s" % doc.id: ("id.pdf", big, "application/pdf")})
        self.assertEqual(doc.state, "missing")
        self.assertIn("too large", page.text)

    def test_one_bad_file_keeps_the_good_one(self):
        good, bad = self.docs[0], self.docs[1]
        self._post(
            {
                "doc_%s" % good.id: ("id.pdf", PDF, "application/pdf"),
                "doc_%s" % bad.id: ("x.pdf", b"MZ" + b"\x00" * 100, "application/pdf"),
            }
        )
        self.assertEqual(good.state, "uploaded")
        self.assertEqual(bad.state, "missing")

    def test_expired_and_unknown_token(self):
        self.assertEqual(self.url_open("/his/hr/hiring/not-a-token").status_code, 404)
        self.hiring.sudo().token_expires_on = self.today - timedelta(days=1)
        page = self.url_open(self.url)
        self.assertIn("expired", page.text)
        self.assertNotIn('name="photo"', page.text)

    def test_accepted_document_not_overwritten(self):
        doc = self.docs[0]
        self._post({"doc_%s" % doc.id: ("id.pdf", PDF, "application/pdf")})
        doc.action_accept()
        stored = doc.file
        other = PDF.replace(b"1.4", b"1.7")
        self._post({"doc_%s" % doc.id: ("id2.pdf", other, "application/pdf")})
        self.assertEqual(doc.state, "accepted")
        self.assertEqual(doc.file, stored)

    def test_photo_kept_once_set(self):
        self._post({"photo": ("me.png", PNG)})
        first = self.hiring.sudo().image_1920
        self.assertTrue(first)
        self._post({"photo": ("me.pdf", PDF, "application/pdf")})
        self.assertEqual(self.hiring.sudo().image_1920, first)

    def test_second_photo_and_accepted_doc_reported(self):
        doc = self.docs[0]
        self._post({"doc_%s" % doc.id: ("id.pdf", PDF, "application/pdf"), "photo": ("me.png", PNG)})
        doc.action_accept()
        page = self._post({"doc_%s" % doc.id: ("id2.pdf", PDF, "application/pdf"), "photo": ("me2.png", PNG)})
        self.assertIn("already accepted", page.text)
        self.assertIn("photo is already on file", page.text)
