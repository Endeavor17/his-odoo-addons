from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_interview import InterviewMixin
from .test_offer import OfferMixin
from .test_renewal import RenewalMixin


@tagged("post_install", "-at_install")
class TestRemind(RenewalMixin, OfferMixin, InterviewMixin, HisAcadCase):
    """HR, 2026-12-22: a button mails the teacher who is late."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()

    def _remind(self, records, user="hr"):
        return records.with_user(self.users[user]).action_his_remind()

    def _reminded(self, record):
        return self.env["his.acad.step"].search_count(
            [("res_model", "=", record._name), ("res_id", "=", record.id), ("step", "=", "Reminder sent")]
        )

    def _new_mails(self, email, before):
        return self._mails(email) - before

    def test_offer_without_an_answer(self):
        sheet = self._priced(email="late.offer@example.dz")
        with self.assertRaises(UserError):
            self._remind(sheet)
        self._validate_and_send(sheet)
        before = self._mails("late.offer@example.dz")
        self._remind(sheet)
        mail = self._new_mails("late.offer@example.dz", before)
        self.assertEqual(len(mail), 1)
        self.assertIn(sheet.sudo().offer_token, mail.body_html)
        self.assertFalse(mail.res_id, "programme heads read the sheet's thread")
        self.assertEqual(self._reminded(sheet), 1)
        for user in ("pedagogy", "validator"):
            with self.subTest(user=user), self.assertRaises(AccessError):
                self._remind(sheet, user)
        sheet.sudo()._his_answer(True)
        with self.assertRaises(UserError):
            self._remind(sheet)

    def _contract(self, name, state):
        contract = self._signed_teacher(name, f"{name.split()[0].lower()}@example.dz", state=state)
        contract._his_request_pieces()
        return contract

    def test_missing_documents_then_signature(self):
        contract = self._contract("Lent Dossier", "documents")
        before = self._mails("lent@example.dz")
        self._remind(contract)
        mail = self._new_mails("lent@example.dz", before)
        self.assertIn("missing", mail.subject)
        before |= mail
        contract._cron_his_acad_piece_reminders()
        self.assertFalse(self._new_mails("lent@example.dz", before), "the automatic one waits three more days")
        contract.state = "complete"
        with self.assertRaises(UserError):
            self._remind(contract)
        contract.state = "convened"
        self._remind(contract)
        mail = self._new_mails("lent@example.dz", before)
        self.assertIn("by hand", mail.body_html)
        contract.teacher_signed_on = date(2026, 12, 1)
        with self.assertRaises(UserError):
            self._remind(contract)

    def test_no_reminder_while_hr_checks_the_pieces(self):
        contract = self._contract("Complet Envoye", "documents")
        pieces = contract.employee_id.his_document_ids.filtered("type_id.his_academic")
        pieces.write({"file": b"UEsDBA==", "state": "uploaded"})
        with self.assertRaises(UserError):
            self._remind(contract)
        pieces[0].with_user(self.users["hr"]).action_reject("Unreadable")
        self._remind(contract)
        self.assertEqual(self._reminded(contract), 1)

    def test_selection_names_who_was_skipped(self):
        late, done = self._contract("Premier Lent", "convened"), self._contract("Second Fini", "signed")
        unreachable = self._contract("Troisieme Muet", "convened")
        unreachable.person_id.email = False
        result = self._remind(late | done | unreachable)
        message = result["params"]["message"]
        self.assertIn("Reminders sent: 1", message)
        self.assertIn("Second Fini, Troisieme Muet", message)
        self.assertEqual([self._reminded(c) for c in (late, done, unreachable)], [1, 0, 0])

    def test_renewal_survey(self):
        contract = self._signed_teacher("Renouvellement Lent", "renew@example.dz")
        self._open()
        renewal = self._renewals().filtered(lambda r: r.person_id == contract.person_id)
        before = self._mails("renew@example.dz")
        self._remind(renewal.with_context(his_acad_today=date(2027, 6, 5)))
        self.assertEqual(len(self._new_mails("renew@example.dz", before)), 1)
        with self.assertRaisesRegex(UserError, "later renewal deadline"):
            self._remind(renewal.with_context(his_acad_today=date(2027, 6, 21)))
