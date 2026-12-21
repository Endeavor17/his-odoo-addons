import base64
import hashlib
import re
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged

from .common import HisHrCase

REPORT = "hr.hr_employee_print_badge"


class TestAcknowledgement(HisHrCase):
    def _request(self):
        return self.env["his.hr.acknowledgement"]._his_request(self.employee, "Badge", REPORT, self.employee)

    def _link_mail(self, ack):
        return self.env["mail.mail"].search([("body_html", "like", "/his/hr/ack/%s" % ack.sudo().token)])

    def test_link_never_in_the_history(self):
        # Le lien vaut signature : toute la RH lit la decharge, pas son lien.
        ack = self._request()
        mail = self._link_mail(ack)
        self.assertEqual(len(mail), 1)
        self.assertFalse(mail.model)
        self.assertIn(self.admin_user.email, mail.reply_to)
        token = ack.sudo().token
        self.assertFalse(self.env["mail.message"].search([("body", "like", token), ("model", "!=", False)]))

    def test_only_hr_administration_resends_and_reads_the_scan(self):
        ack = self._request()
        hr_user = self.env["res.users"].create(
            {
                "name": "Rania RH",
                "login": "rania.rh@his.test",
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id, self.env.ref("hr.group_hr_user").id])],
            }
        )
        with self.assertRaisesRegex(AccessError, "Only HR Administration"):
            ack.with_user(hr_user).action_resend()
        ack.with_user(self.admin_user).action_resend()
        ack.sudo().paper_scan = base64.b64encode(b"%PDF scan")
        with self.assertRaises(AccessError):
            ack.with_user(hr_user).read(["paper_scan"])
        self.assertTrue(ack.with_user(self.payroll_user).read(["paper_scan"])[0]["paper_scan"])

    def test_request_stores_pdf_hash(self):
        ack = self._request()
        raw = base64.b64decode(ack.document)
        self.assertEqual(ack.document_sha256, hashlib.sha256(raw).hexdigest())
        self.assertEqual(ack.state, "pending")
        self.assertTrue(ack.sudo().token)

    def test_request_emails_the_link(self):
        ack = self._request()
        self.assertEqual(ack.recipient_email, "sara@perso.test")
        mail = self._link_mail(ack)
        self.assertEqual(len(mail), 1)
        # le gabarit peut convertir l'adresse en contact destinataire
        recipients = " ".join([mail.email_to or "", *mail.recipient_ids.mapped("email")])
        self.assertIn("sara@perso.test", recipients)
        self.assertIn("/his/hr/ack/%s" % ack.sudo().token, mail.body_html)

    def test_request_handed_over_without_link(self):
        # Remis en main propre (certificat de travail) : ni lien, ni courriel, ni relance ; le scan fait foi.
        mails = self.env["mail.mail"].search_count([])
        ack = self.env["his.hr.acknowledgement"]._his_request(
            self.employee, "Badge", REPORT, self.employee, send_link=False
        )
        self.assertTrue(ack.document)  # QWeb prints HTML in tests (no wkhtmltopdf)
        self.assertFalse(ack.sudo().token)
        self.assertFalse(ack.expires_on)
        ack.with_user(self.admin_user).action_resend()
        self.assertFalse(ack.sudo().token)
        self.assertEqual(self.env["mail.mail"].search_count([]), mails)
        ack.sudo().paper_scan = base64.b64encode(b"%PDF scan")
        ack.action_mark_paper()
        self.assertTrue(ack.is_done)

    def test_request_without_employee_uses_signer(self):
        # une future recrue : pas encore de salarie, le signataire est donne
        ack = self.env["his.hr.acknowledgement"]._his_request(
            self.employee, "Contract", REPORT, signer_name="Nadia Nouvelle", signer_email="nadia@perso.test"
        )
        self.assertFalse(ack.employee_id)
        self.assertEqual(ack.recipient_email, "nadia@perso.test")
        mail = self._link_mail(ack)
        recipients = " ".join([mail.email_to or "", *mail.recipient_ids.mapped("email")])
        self.assertIn("nadia@perso.test", recipients)
        self.assertFalse(ack._his_sign("Sara Salariee", "10.0.0.1"))
        self.assertTrue(ack._his_sign("nadia nouvelle", "10.0.0.1"))

    def test_request_with_employee_unchanged(self):
        ack = self._request()
        self.assertEqual(ack.signer_name, "Sara Salariee")
        self.assertEqual(ack.signer_email, "sara@perso.test")

    def test_sign_with_matching_name(self):
        ack = self._request()
        self.assertTrue(ack._his_sign("  sara   SALARIEE ", "10.0.0.1"))
        self.assertEqual(ack.state, "signed")
        self.assertEqual(ack.signed_ip, "10.0.0.1")
        self.assertTrue(ack.is_done)

    def test_sign_refuses_other_name(self):
        ack = self._request()
        self.assertFalse(ack._his_sign("Someone Else", "10.0.0.1"))
        self.assertEqual(ack.state, "pending")

    def test_second_sign_is_refused(self):
        ack = self._request()
        ack._his_sign("Sara Salariee", "10.0.0.1")
        first = ack.signed_at
        self.assertFalse(ack._his_sign("Sara Salariee", "10.0.0.2"))
        self.assertEqual(ack.signed_at, first)
        self.assertEqual(ack.signed_ip, "10.0.0.1")

    def test_expired_link_cannot_sign(self):
        ack = self._request()
        ack.expires_on = fields.Date.today() - timedelta(days=1)
        self.assertFalse(ack._his_sign("Sara Salariee", "10.0.0.1"))
        self.env["his.hr.acknowledgement"]._cron_expire()
        self.assertEqual(ack.state, "expired")

    def test_resend_gives_a_new_link(self):
        ack = self._request()
        old = ack.sudo().token
        ack.state = "expired"
        ack.action_resend()
        self.assertEqual(ack.state, "pending")
        self.assertNotEqual(ack.sudo().token, old)

    def test_paper_route_needs_scan(self):
        ack = self._request()
        with self.assertRaises(UserError):
            ack.action_mark_paper()
        ack.paper_scan = base64.b64encode(b"%PDF-1.4 scan")
        ack.action_mark_paper()
        self.assertEqual(ack.state, "paper")
        self.assertTrue(ack.is_done)

    def test_hr_officer_cannot_forge_a_signature(self):
        ack = self._request()
        officer = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Tina Talent",
                    "login": "talent.ack@his.test",
                    "group_ids": [(6, 0, [self.env.ref("his_hr_dossier.group_hr_talent").id])],
                }
            )
        )
        with self.assertRaises(AccessError):
            ack.with_user(officer).read(["link_url"])
        with self.assertRaises(AccessError):
            ack.with_user(officer).write({"state": "signed"})
        with self.assertRaises(AccessError):
            ack.with_user(self.admin_user).write({"state": "signed", "signed_name": "Sara Salariee"})
        self.assertEqual(ack.state, "pending")

    def test_source_callback_called_once(self):
        Employee = type(self.env["hr.employee"])
        with patch.object(Employee, "_his_on_acknowledged", create=True) as callback:
            ack = self._request()
            ack._his_sign("Sara Salariee", "10.0.0.1")
            ack._his_sign("Sara Salariee", "10.0.0.1")
        callback.assert_called_once()


@tagged("post_install", "-at_install")
class TestAcknowledgementPage(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["ir.config_parameter"].sudo().set_param("his_hr.default_lang", "en_US")
        cls.employee = cls.env["hr.employee"].create({"name": "Nadia Nouvelle", "private_email": "nadia@perso.test"})
        cls.ack = cls.env["his.hr.acknowledgement"]._his_request(cls.employee, "Badge", REPORT, cls.employee)
        cls.url = "/his/hr/ack/%s" % cls.ack.sudo().token

    def _sign(self, name):
        page = self.url_open(self.url)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        return self.url_open(self.url, data={"csrf_token": csrf, "typed_name": name})

    def test_page_shows_first_name_only(self):
        page = self.url_open(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Nadia", page.text)
        self.assertNotIn("Nouvelle", page.text)

    def test_sign_through_the_page(self):
        self.assertEqual(self._sign("Nadia Nouvelle").status_code, 200)
        self.assertEqual(self.ack.state, "signed")

    def test_second_post_says_already_signed(self):
        self._sign("Nadia Nouvelle")
        first = self.ack.signed_at
        page = self.url_open(self.url)
        self.assertIn("already", page.text)
        self.assertNotIn('name="typed_name"', page.text)
        self.assertEqual(self.ack.signed_at, first)

    def test_unknown_token_is_404(self):
        page = self.url_open("/his/hr/ack/not-a-real-token")
        self.assertEqual(page.status_code, 404)
        self.assertIn("not valid", page.text)

    def test_pdf_download(self):
        page = self.url_open(self.url + "/pdf")
        self.assertEqual(page.status_code, 200)

    def test_pdf_not_served_once_signed(self):
        self._sign("Nadia Nouvelle")
        self.assertEqual(self.url_open(self.url + "/pdf").status_code, 404)

    def test_expired_by_date_says_expired(self):
        # avant le passage du cron : la date suffit
        self.ack.sudo().expires_on = fields.Date.today() - timedelta(days=1)
        page = self.url_open(self.url)
        self.assertIn("expired", page.text)
        self.assertNotIn('name="typed_name"', page.text)
