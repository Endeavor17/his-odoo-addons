import base64

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_attestation import AttestationMixin
from .test_contract import ContractMixin
from .test_interview import InterviewMixin

SCAN = base64.b64encode(b"%PDF-1.4 signed attestation")


@tagged("post_install", "-at_install")
class TestAttestationBatch(AttestationMixin, ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._attestation_setup()

    def _checked(self, name="Batch Teacher"):
        person = self._person(name=name)
        person.email = f"{name.split()[0].lower()}@example.dz"
        self._signed(person)
        attestation = self._generate(person)
        attestation.action_check()
        return attestation

    def _signed_attestation(self, name="Signed Teacher"):
        attestation = self._checked(name)
        attestation.action_add_to_batch()
        attestation.batch_id.with_user(self.users["hr"]).action_send()
        attestation.batch_id.with_user(self.users["director"]).action_return()
        return attestation

    def test_checked_attestations_go_to_the_director(self):
        first, second = self._checked("Teacher One"), self._checked("Teacher Two")
        (first | second).action_add_to_batch()
        batch = first.batch_id
        self.assertEqual((len(batch), batch.kind, batch.attestation_ids), (1, "attestations", first | second))
        batch.with_user(self.users["hr"]).action_send()
        self.assertEqual(set((first | second).mapped("state")), {"signing"})
        todo = batch.activity_ids.filtered(lambda a: a.user_id == self.users["director"])
        self.assertIn("attestation", todo.summary.lower())
        self.assertIn("Sent for signature", first.sudo().his_step_ids.mapped("step"))

    def test_batch_kinds_do_not_mix(self):
        contract = self._make(self._sheet(self._person(name="Contract Teacher")))
        contract.sudo().state = "convened"
        contract.with_user(self.users["hr"]).action_add_to_batch()
        attestation = self._checked()
        attestation.action_add_to_batch()
        self.assertNotEqual(attestation.batch_id, contract.batch_id)
        self.assertEqual((contract.batch_id.kind, attestation.batch_id.kind), ("contracts", "attestations"))
        generated = self._generate(self._signed_person())
        with self.assertRaises(UserError):
            generated.action_add_to_batch()
        batch = attestation.batch_id
        attestation.sudo().state = "generated"
        with self.assertRaises(UserError):
            batch.with_user(self.users["hr"]).action_send()

    def _signed_person(self):
        person = self._person(name="Other Unchecked")
        self._signed(person)
        return person

    def test_return_signs_with_the_date(self):
        attestation = self._signed_attestation()
        self.assertEqual((attestation.state, attestation.date_signed), ("signed", fields.Date.today()))
        self.assertIn("Signed", attestation.sudo().his_step_ids.mapped("step"))
        self.assertEqual(attestation.batch_id.state, "returned")

    def test_handed_needs_the_scan(self):
        attestation = self._signed_attestation()
        with self.assertRaises(UserError):
            attestation.action_handed()
        checked = self._checked("Early Scan")
        with self.assertRaises(UserError):
            checked.write({"signed_scan": SCAN})
        for key in ("director", "pedagogy"):
            with self.assertRaises(AccessError):
                attestation.with_user(self.users[key]).write({"signed_scan": SCAN})

    def test_handed_files_a_copy_in_the_employee_file(self):
        attestation = self._signed_attestation()
        attestation.write({"signed_scan": SCAN})
        attestation.action_handed()
        self.assertEqual((attestation.state, attestation.handed_on), ("handed", fields.Date.today()))
        doc = attestation.sudo().document_id
        self.assertEqual(doc.type_id, self.env.ref("his_hr_academic.doc_type_acad_attestation"))
        self.assertEqual((doc.employee_id, doc.state), (attestation.employee_id, "accepted"))
        self.assertEqual(doc.file, SCAN)
        self.assertFalse(doc.type_id.his_academic, "never asked as a teacher piece")
        with self.assertRaises(UserError):
            attestation.write({"signed_scan": base64.b64encode(b"%PDF-1.4 other")})

    def test_handed_mails_in_teacher_language(self):
        attestation = self._signed_attestation("Mailed Teacher")
        attestation.write({"signed_scan": SCAN})
        attestation.action_handed()
        mail = self._mails("mailed@example.dz")
        self.assertTrue(mail.filtered(lambda m: "/my/teaching" in m.body_html))
