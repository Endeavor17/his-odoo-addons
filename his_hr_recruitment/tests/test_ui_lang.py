"""Audit UX RH (2026-12-03), bug 8 : un candidat sans langue recoit ses
courriels et voit sa page en francais, pas en anglais."""

from odoo.addons.his_hr_dossier.tests.common import his_french
from odoo.tests import HttpCase, tagged

from .common import HisRecruitmentCase


@tagged("post_install", "-at_install")
class TestLangueCandidat(HttpCase, HisRecruitmentCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        his_french(cls, "his_hr_recruitment")

    def test_courriel_et_page_en_francais_sans_langue(self):
        app = self._kept()
        app.partner_id.lang = False
        self.env["mail.mail"].search([("email_to", "ilike", "nadia@cand.test")]).unlink()
        app._his_send("his_hr_recruitment.mail_template_applicant_received")
        mail = self._mails_to("nadia@cand.test")
        self.assertIn("Nous avons reçu votre candidature", mail.subject)
        page = self.url_open("/his/hr/candidate/%s" % app.sudo().his_token).text
        self.assertIn("Choisissez", page)
        self.assertNotIn("Choose your interview time", page)
