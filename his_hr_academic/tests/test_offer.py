import re

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin


class OfferMixin(ContractMixin, InterviewMixin):
    def _draft(self, rank="MCA", modes=("classroom",), email="offer@example.dz"):
        person = self._person(rank=rank)
        person.email = email
        sheet = self._sheet(person, modes=modes)
        sheet.write({"state": "draft", "source": "renewal"})
        return sheet

    def _priced(self, **kw):
        sheet = self._draft(**kw)
        sheet.with_user(self.users["pedagogy"]).action_submit()
        return sheet


@tagged("post_install", "-at_install")
class TestOffer(OfferMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()

    def _hr(self, record):
        return record.with_user(self.users["hr"])

    def test_handover_sets_the_grid_rate_and_tells_faculty_affairs(self):
        sheet = self._priced()
        line = sheet.line_ids.sudo()
        self.assertEqual((sheet.state, line.hourly_rate, line.planned_amount), ("priced", 3600, 3600 * 18))
        self.assertEqual(sheet.activity_ids.user_id, self.users["hr"])
        with self.assertRaises(UserError):
            sheet.line_ids.with_user(self.users["pedagogy"]).write({"weeks": 3})

    def test_only_faculty_affairs_send_and_record(self):
        sheet = self._priced()
        for user in ("pedagogy", "director"):
            with self.subTest(user=user), self.assertRaises(AccessError):
                sheet.with_user(self.users[user]).action_send()
        self._hr(sheet).action_send()
        for method in ("action_record_accept", "action_revise"):
            with self.subTest(method=method), self.assertRaises(AccessError):
                getattr(sheet.with_user(self.users["pedagogy"]), method)()

    def test_programme_heads_never_reach_the_price(self):
        sheet = self._priced()
        self._hr(sheet.line_ids).write({"hourly_rate": 5000, "rate_reason": "Rare specialist"})
        self._hr(sheet).action_send()
        self.env.invalidate_all()
        head = sheet.with_user(self.users["pedagogy"])
        for name in ("total_amount", "offer_pdf", "offer_url", "offer_token"):
            with self.subTest(field=name), self.assertRaises(AccessError):
                head.read([name])
        for name in ("hourly_rate", "grid_rate", "rate_reason", "planned_amount"):
            with self.subTest(field=name), self.assertRaises(AccessError):
                head.line_ids.read([name])
        # Nothing with a price hangs on the sheet itself: attachments, messages, decisions.
        Attachment = self.env["ir.attachment"].with_user(self.users["pedagogy"])
        self.assertFalse(Attachment.search([("res_model", "=", "his.acad.sheet"), ("res_id", "=", sheet.id)]))
        stored = (
            self.env["ir.attachment"]
            .sudo()
            .search([("res_model", "=", "his.acad.sheet"), ("res_id", "=", sheet.id), ("res_field", "=", "offer_pdf")])
        )
        self.assertEqual(len(stored), 1)
        with self.assertRaises(AccessError):
            stored.with_user(self.users["pedagogy"]).read(["datas"])
        self.assertFalse(sheet.sudo().message_ids.attachment_ids)
        self.assertNotIn("5000", " ".join(filter(None, head.his_step_ids.mapped("reason"))))
        steps = self.env["his.acad.step"].with_user(self.users["pedagogy"])
        self.assertFalse(steps.search([("step", "=", "Rate exception")]))

    def test_exception_needs_a_reason_and_is_logged(self):
        sheet = self._priced()
        line = self._hr(sheet.line_ids)
        line.hourly_rate = 5000
        with self.assertRaises(UserError):
            self._hr(sheet).action_send()
        line.rate_reason = "Agreed with the Director"
        self._hr(sheet).action_send()
        step = self.env["his.acad.step"].sudo().search([("res_model", "=", line._name), ("res_id", "=", line.id)])
        self.assertIn("5000 DA / 3600 DA: Agreed with the Director", step.reason)

    def test_form_saves_the_rate_of_a_line(self):
        sheet = self._priced()
        line = sheet.line_ids
        self._hr(sheet).write({"line_ids": [(1, line.id, {"hourly_rate": 4000, "rate_reason": "Exception"})]})
        self.assertEqual(line.sudo().hourly_rate, 4000)
        for command in ((1, line.id, {"weeks": 2}), (2, line.id), (0, 0, {"module_id": self.mod_b.id})):
            with self.subTest(command=command), self.assertRaises(UserError):
                self._hr(sheet).write({"line_ids": [command]})

    def test_no_grid_rate_is_never_sent_at_zero(self):
        sheet = self._priced(rank=False)
        self.assertEqual(sheet.line_ids.sudo().hourly_rate, 0)
        with self.assertRaises(UserError):
            self._hr(sheet).action_send()

    def test_acceptance_opens_one_contract_at_the_accepted_rate(self):
        sheet = self._priced()
        self._hr(sheet.line_ids).write({"hourly_rate": 4000, "rate_reason": "Exception"})
        self._hr(sheet).action_send()
        self.assertFalse(self._contracts(sheet.person_id), "no contract before the answer")
        self.assertTrue(sheet.sudo()._his_answer(True))
        self.assertFalse(sheet.sudo()._his_answer(True), "a second click changes nothing")
        self.assertFalse(sheet.sudo()._his_answer(False, "Changed my mind"))
        contract = self._contracts(sheet.person_id)
        self.assertEqual((len(contract), contract.line_ids.hourly_rate), (1, 4000))
        self.assertEqual(contract.company_id, sheet.company_id)
        with self.assertRaises(UserError):
            self._hr(contract.line_ids).write({"hourly_rate": 4500})

    def test_decline_then_revise_and_send_again(self):
        sheet = self._priced()
        self._hr(sheet).action_send()
        number, token = sheet.offer_number, sheet.sudo().offer_token
        sheet.sudo()._his_answer(False, "Too far")
        self.assertEqual((sheet.state, sheet.answer_reason), ("declined", "Too far"))
        self.assertFalse(self._contracts(sheet.person_id))
        self.assertEqual(sheet.activity_ids.user_id, self.users["hr"])
        self._hr(sheet).action_revise()
        self.assertEqual((sheet.state, sheet.answered_on), ("draft", False))
        self._send_offer(sheet, accept=True)
        self.assertEqual((sheet.state, sheet.offer_number), ("accepted", number))
        self.assertNotEqual(sheet.sudo().offer_token, token)

    def test_send_back_needs_a_reason_and_keeps_the_agreed_rate(self):
        sheet = self._priced()
        self._hr(sheet.line_ids).write({"hourly_rate": 4000, "rate_reason": "Exception"})
        with self.assertRaises(UserError):
            self._hr(sheet).action_send_back()
        self._hr(sheet).action_send_back(reason="Wrong hours")
        self.assertEqual(sheet.state, "draft")
        sheet.line_ids.with_user(self.users["pedagogy"]).weeks = 10
        sheet.with_user(self.users["pedagogy"]).action_submit()
        self.assertEqual(sheet.line_ids.sudo().hourly_rate, 4000)

    def test_numbers_follow_the_semester(self):
        first, second = self._send_offer(self._draft()), self._send_offer(self._draft(email="o2@example.dz"))
        letter = "F" if self.semester.season == "fall" else "S"
        prefix = f"{letter}{self.semester.date_start.year % 100:02d}ODT-"
        self.assertEqual([first.offer_number, second.offer_number], [f"{prefix}1", f"{prefix}2"])

    def test_document_labels(self):
        sheet = self._priced().sudo()
        self.assertIn("3 600", sheet.rate_sentence)
        self.assertEqual(sheet.total_amount_label, "64 800.00")
        sheet.line_ids.copy({"hourly_rate": 2500, "sheet_id": sheet.id})
        self.assertNotIn("600", sheet.rate_sentence, "several rates: the clause points to the table")


@tagged("post_install", "-at_install")
class TestOfferPage(OfferMixin, HisAcadCase, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()

    def setUp(self):
        super().setUp()
        self.sheet = self._send_offer(self._draft())
        self.url = f"/his/acad/offer/{self.sheet.sudo().offer_token}"

    def _answer(self, **data):
        page = self.url_open(self.url)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        return self.url_open(self.url, data={"csrf_token": csrf, **data})

    def test_reading_the_offer_answers_nothing(self):
        page = self.url_open(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.sheet.offer_number, page.text)
        self.assertIn("64 800.00", page.text)
        self.assertTrue(self.url_open(self.url + "/pdf").content.startswith(b"%PDF"))
        self.assertEqual(self.sheet.state, "sent")

    def test_accept_from_the_page(self):
        page = self._answer(answer="accept")
        self.assertIn("o_his_offer_accepted", page.text)
        self.assertEqual(self.sheet.state, "accepted")
        self.assertEqual(self._contracts(self.sheet.person_id).state, "created")

    def test_decline_needs_a_reason(self):
        self._answer(answer="decline", reason="  ")
        self.assertEqual(self.sheet.state, "sent")
        page = self._answer(answer="decline", reason="Not available")
        self.assertIn("o_his_offer_declined", page.text)
        self.assertEqual((self.sheet.state, self.sheet.answer_reason), ("declined", "Not available"))

    def test_old_or_unknown_link(self):
        self.sheet.with_user(self.users["hr"]).action_revise()
        for url in (self.url, "/his/acad/offer/nothing"):
            page = self.url_open(url)
            self.assertEqual(page.status_code, 404)
            self.assertIn("o_his_offer_invalid", page.text)
        self.assertEqual(self.url_open(self.url + "/pdf").status_code, 404)
