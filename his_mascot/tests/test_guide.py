# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
from unittest.mock import patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, new_test_user, tagged

PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@tagged("post_install", "-at_install")
class TestGuide(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        new_test_user(cls.env, login="mascot_emp", groups="base.group_user")
        new_test_user(cls.env, login="mascot_portal", groups="base.group_portal")
        cls.env.company.his_mascot_guide_pdf = False

    def _upload(self, content, name="guide.pdf"):
        self.env["res.config.settings"].create(
            {"his_mascot_guide_pdf": base64.b64encode(content), "his_mascot_guide_filename": name}
        ).execute()

    def test_no_pdf_is_404(self):
        self.authenticate("mascot_emp", "mascot_emp")
        self.assertEqual(self.url_open("/his_mascot/guide").status_code, 404)

    def test_internal_user_reads_the_pdf(self):
        self._upload(PDF)
        self.authenticate("mascot_emp", "mascot_emp")
        res = self.url_open("/his_mascot/guide")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["Content-Type"].split(";")[0], "application/pdf")
        self.assertTrue(res.content.startswith(b"%PDF-"))
        self.assertNotIn("attachment", res.headers.get("Content-Disposition", ""))
        res = self.url_open("/his_mascot/guide?download=1")
        self.assertIn("attachment", res.headers["Content-Disposition"])

    def test_others_are_refused(self):
        self._upload(PDF)
        res = self.url_open("/his_mascot/guide", allow_redirects=False)
        self.assertNotEqual(res.status_code, 200)
        self.authenticate("mascot_portal", "mascot_portal")
        res = self.url_open("/his_mascot/guide", allow_redirects=False)
        self.assertNotEqual(res.status_code, 200)
        self.assertNotIn(b"%PDF", res.content)

    def test_png_refused(self):
        with self.assertRaises(ValidationError):
            self._upload(PNG, "guide.png")

    def test_portal_cannot_read_the_pdf_field(self):
        self._upload(PDF)
        portal = self.env["res.users"].search([("login", "=", "mascot_portal")])
        with self.assertRaises(AccessError):
            self.env.company.with_user(portal).read(["his_mascot_guide_pdf"])

    def test_has_guide_reads_no_file(self):
        # chaque chargement de page demande s'il y a un guide : sans lire le PDF
        self._upload(PDF)
        company = self.env.company
        company.invalidate_recordset()
        Attachment = type(self.env["ir.attachment"])
        with patch.object(Attachment, "_file_read", side_effect=AssertionError("PDF read")):
            self.assertTrue(company._his_mascot_has_guide())
