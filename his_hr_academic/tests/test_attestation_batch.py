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
        contract.sudo().write({"state": "convened", "teacher_signed_on": "2026-12-01"})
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

    def test_attestation_copy_never_asked_at_hiring(self):
        doc_type = self.env.ref("his_hr_academic.doc_type_acad_attestation")
        Type = self.env["his.hr.document.type"]
        for contract_type in self.env["hr.contract.type"].search([]):
            self.assertNotIn(doc_type, Type._his_required("hiring", contract_type), contract_type.name)

    def test_handed_reopens_portal_login(self):
        attestation = self._signed_attestation("Returning Teacher")
        contract = self.env["his.acad.contract"].search([("person_id", "=", attestation.person_id.id)], limit=1)
        user = contract.sudo()._his_portal_user()
        user.active = False
        attestation.write({"signed_scan": SCAN})
        attestation.action_handed()
        self.assertTrue(user.active)

    def test_handed_with_archived_internal_login_notes_and_hands(self):
        attestation = self._signed_attestation("Staff Teacher")
        internal = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create({"name": "Staff Teacher", "login": "staff.teacher@his.test"})
        )
        attestation.employee_id.sudo().user_id = internal
        internal.active = False
        attestation.write({"signed_scan": SCAN})
        attestation.action_handed()
        self.assertEqual(attestation.state, "handed")
        self.assertTrue(attestation.sudo().message_ids.filtered(lambda m: "archived" in (m.body or "")))
        self.assertFalse(internal.active)

    def test_empty_contract_batch_keeps_its_message(self):
        batch = self.env["his.acad.batch"].with_user(self.users["hr"]).create({"kind": "contracts"})
        with self.assertRaisesRegex(UserError, "Add the convened contracts"):
            batch.action_send()

    def test_handover_mail_renders_in_french_and_arabic(self):
        # A2: no year and no French-only name any more; both languages render.
        for lang in ("fr_FR", "ar_001"):
            self.env["res.lang"]._activate_lang(lang)
        self.env.ref("base.module_his_hr_academic")._update_translations(["fr_FR", "ar_001"])
        attestation = self._signed_attestation("Arabic Teacher")
        template = self.env.ref("his_hr_academic.mail_template_acad_attestation_handed")
        for lang, word in (("fr_FR", "attestation"), ("ar_001", "شهادة")):
            subject = template.with_context(lang=lang)._render_field("subject", attestation.ids)[attestation.id]
            body = template.with_context(lang=lang)._render_field("body_html", attestation.ids)[attestation.id]
            self.assertIn(word, body.lower() if lang == "fr_FR" else body)
            self.assertIn("Arabic Teacher", body)
            self.assertNotIn("2025-2026", subject + body)
