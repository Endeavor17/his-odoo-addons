import base64

from odoo.tests import HttpCase, tagged

from . import test_portal  # the module, not the class: its tests must not run twice
from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin

SCAN = b"%PDF-1.4 signed attestation scan"


@tagged("post_install", "-at_install")
class TestAttestationPortal(ContractMixin, InterviewMixin, HisAcadCase, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()
        cls.mine = test_portal.TestPortal._teacher.__func__(cls, "Portal Teacher", "portal.teacher@example.dz")
        cls.other = test_portal.TestPortal._teacher.__func__(cls, "Other Teacher", "other.teacher@example.dz")

    def _attestation(self, contract, state="handed"):
        return (
            self.env["his.acad.attestation"]
            .sudo()
            .create(
                {
                    "person_id": contract.person_id.id,
                    "company_id": contract.company_id.id,
                    "state": state,
                    "signed_scan": base64.b64encode(SCAN),
                }
            )
        )

    def _login(self):
        user = self.mine.person_id.partner_id.user_ids
        self.authenticate(user.login, "Teach-Portal-2026")

    def test_portal_lists_handed_attestations(self):
        handed = self._attestation(self.mine)
        pending = self._attestation(self.mine, state="signed")
        self._login()
        page = self.url_open("/my/teaching").text
        self.assertIn(f"/my/teaching/attestation/{handed.id}/pdf", page)
        self.assertNotIn(f"/my/teaching/attestation/{pending.id}/pdf", page)
        self.assertNotIn(
            "Academic year", page.split("My attestations")[-1].split("My file")[0], "no year column any more"
        )

    def test_portal_downloads_the_signed_scan(self):
        handed = self._attestation(self.mine)
        self._login()
        response = self.url_open(f"/my/teaching/attestation/{handed.id}/pdf")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, SCAN)
        self.assertEqual(response.headers["Content-Type"], "application/pdf")

    def test_portal_attestation_of_another_teacher_is_404(self):
        theirs = self._attestation(self.other)
        self._login()
        self.assertEqual(self.url_open(f"/my/teaching/attestation/{theirs.id}/pdf").status_code, 404)
        self.assertNotIn(theirs.name, self.url_open("/my/teaching").text)

    def test_portal_hides_unhanded(self):
        # Both carry the signed scan: only the state keeps them out (review 8.4 I1).
        signed = self._attestation(self.mine, state="signed")
        cancelled = self._attestation(self.mine, state="cancelled")
        self._login()
        for attestation in (signed, cancelled):
            self.assertEqual(self.url_open(f"/my/teaching/attestation/{attestation.id}/pdf").status_code, 404)
