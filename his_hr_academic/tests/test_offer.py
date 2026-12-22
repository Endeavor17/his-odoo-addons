import re
from unittest.mock import patch

from odoo.exceptions import AccessError, ConcurrencyError, UserError
from odoo.tests import Form, HttpCase, tagged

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
        self._validate_and_send(sheet)
        for method in ("action_record_accept", "action_revise"):
            with self.subTest(method=method), self.assertRaises(AccessError):
                getattr(sheet.with_user(self.users["pedagogy"]), method)()

    def test_programme_heads_never_reach_the_price(self):
        sheet = self._priced()
        self._hr(sheet.line_ids).write({"hourly_rate": 5000, "rate_reason": "Rare specialist"})
        self._validate_and_send(sheet)
        sheet.sudo()._his_answer(False, "5000 DA is too low for me")
        self.env.invalidate_all()
        head = sheet.with_user(self.users["pedagogy"])
        for name in ("total_amount", "offer_pdf", "offer_url", "offer_token", "answer_reason"):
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

    # --- HR request of 2026-12-22: someone else validates the offer before the teacher gets it --------

    def test_offer_is_validated_by_someone_else(self):
        sheet = self._priced()
        with self.assertRaises(UserError):
            self._hr(sheet).action_send()
        self._hr(sheet).action_submit_validation()
        validator = self.users["validator"]
        self.assertEqual((sheet.state, sheet.activity_ids.user_id), ("to_validate", validator))
        for user in ("hr", "pedagogy", "director"):
            with self.subTest(user=user), self.assertRaises(AccessError):
                sheet.with_user(self.users[user]).action_validate()
        with self.assertRaises(UserError):
            self._hr(sheet).action_send()
        sheet.with_user(validator).action_validate()
        self.assertEqual((sheet.state, sheet.activity_ids.user_id), ("validated", self.users["hr"]))
        self.assertIn("Offer validated", sheet.sudo().his_step_ids.mapped("step"))
        with self.assertRaises(AccessError):
            sheet.with_user(validator).action_send()
        self._hr(sheet).action_send()
        self.assertEqual(sheet.state, "sent")

    def test_validator_reads_the_price_and_changes_nothing(self):
        sheet = self._priced()
        self._hr(sheet).action_submit_validation()
        self.env.invalidate_all()
        seen = sheet.with_user(self.users["validator"])
        form = Form(seen)
        self.assertEqual((form.total_amount, seen.line_ids.hourly_rate), (3600 * 18, 3600))
        for vals in ({"state": "validated"}, {"semester_id": sheet.semester_id.id}):
            with self.subTest(vals=vals), self.assertRaises(AccessError):
                seen.write(vals)
        with self.assertRaises(AccessError):
            seen.line_ids.write({"hourly_rate": 9000, "rate_reason": "Mine"})
        for method in ("action_submit", "action_submit_validation", "action_revise", "action_record_accept"):
            with self.subTest(method=method), self.assertRaises(AccessError):
                getattr(seen, method)()
        with self.assertRaises(AccessError):
            self.env["his.acad.pay.line"].with_user(self.users["validator"]).search([])

    def test_refused_offer_goes_back_to_the_price(self):
        sheet = self._priced()
        self._hr(sheet).action_submit_validation()
        validator = sheet.with_user(self.users["validator"])
        with self.assertRaises(UserError):
            validator.action_refuse()
        with self.assertRaises(AccessError):
            self._hr(sheet).action_refuse(reason="Mine")
        self._reason(sheet, "action_refuse", "Too many hours", self.users["validator"])
        self.assertEqual((sheet.state, sheet.activity_ids.user_id), ("priced", self.users["hr"]))
        step = sheet.sudo().his_step_ids.filtered(lambda s: s.step == "Offer not validated")
        self.assertEqual((step.decision, step.reason), ("rejected", "Too many hours"))
        self._validate_and_send(sheet)

    def test_price_locked_from_the_submission(self):
        sheet = self._priced()
        for submit in ("action_submit_validation", "action_validate"):
            user = "hr" if submit == "action_submit_validation" else "validator"
            getattr(sheet.with_user(self.users[user]), submit)()
            with self.subTest(state=sheet.state), self.assertRaises(UserError):
                self._hr(sheet.line_ids).write({"hourly_rate": 9000, "rate_reason": "After the check"})
            with self.subTest(state=sheet.state), self.assertRaises(UserError):
                sheet.line_ids.with_user(self.users["pedagogy"]).write({"weeks": 3})
        self._hr(sheet).action_revise()
        self.assertEqual(sheet.state, "priced")
        self._hr(sheet.line_ids).write({"hourly_rate": 4000, "rate_reason": "Agreed"})
        with self.assertRaises(UserError):
            self._hr(sheet).action_send()

    def test_nobody_validates_their_own_offer(self):
        sheet = self._priced()
        self._hr(sheet).action_submit_validation()
        sheet.person_id.sudo().partner_id = self.users["validator"].partner_id
        with self.assertRaisesRegex(UserError, "your own teaching"):
            sheet.with_user(self.users["validator"]).action_validate()

    def test_validator_approves_the_price_on_screen(self):
        sheet = self._priced()
        self._hr(sheet).action_submit_validation()
        seen = sheet.with_user(self.users["validator"]).with_context(his_seen_total=3600 * 18)
        self._hr(sheet).action_revise()
        self._hr(sheet.line_ids).write({"hourly_rate": 9000, "rate_reason": "Later"})
        self._hr(sheet).action_submit_validation()
        with self.assertRaisesRegex(UserError, "changed"):
            seen.action_validate()
        seen.with_context(his_seen_total=9000 * 18).action_validate()
        self.assertEqual(sheet.state, "validated")

    def test_to_do_goes_to_a_validator_who_may_act(self):
        other = self.users["validator"].copy({"login": "acad.validator2@his.test"})
        sheet = self._priced()
        sheet.person_id.sudo().partner_id = self.users["validator"].partner_id
        self._hr(sheet).action_submit_validation()
        self.assertEqual(sheet.activity_ids.user_id, other)
        self._hr(sheet).action_revise()
        other.active = False
        with self.assertRaisesRegex(UserError, "Offer Validation"):
            self._hr(sheet).action_submit_validation()

    def test_submission_needs_a_validator(self):
        sheet = self._priced()
        self.env.ref("his_hr_academic.group_acad_validator").sudo().user_ids = False
        with self.assertRaisesRegex(UserError, "Offer Validation"):
            self._hr(sheet).action_submit_validation()
        self.assertEqual(sheet.state, "priced")

    def test_exception_needs_a_reason_and_is_logged(self):
        sheet = self._priced()
        line = self._hr(sheet.line_ids)
        line.hourly_rate = 5000
        with self.assertRaises(UserError):
            self._validate_and_send(sheet)
        line.rate_reason = "Agreed with the Director"
        self._validate_and_send(sheet)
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
            self._validate_and_send(sheet)

    def test_acceptance_opens_one_contract_at_the_accepted_rate(self):
        sheet = self._priced()
        self._hr(sheet.line_ids).write({"hourly_rate": 4000, "rate_reason": "Exception"})
        self._validate_and_send(sheet)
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
        self._validate_and_send(sheet)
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

    def test_module_change_drops_the_agreed_exception(self):
        sheet = self._priced()
        self._hr(sheet.line_ids).write({"hourly_rate": 4000, "rate_reason": "Exception"})
        self._validate_and_send(sheet)
        self._hr(sheet).action_revise()
        self.assertEqual(sheet.activity_ids.user_id, self.users["pedagogy"], "the head who handed it over corrects it")
        sheet.line_ids.with_user(self.users["pedagogy"]).module_id = self.mod_b
        sheet.with_user(self.users["pedagogy"]).action_submit()
        line = sheet.line_ids.sudo()
        self.assertEqual((line.hourly_rate, line.rate_reason), (3600, False))

    def test_reason_without_exception_follows_the_grid(self):
        sheet = self._priced()
        self._hr(sheet.line_ids).rate_reason = "Typed by mistake"
        self._hr(sheet).action_send_back(reason="Wrong grade")
        sheet.person_id.sudo().rang_academique = "PROF"
        sheet.with_user(self.users["pedagogy"]).action_submit()
        self.assertEqual(sheet.line_ids.sudo().hourly_rate, 4200)

    def test_handed_over_sheet_is_opened_not_doubled(self):
        _need, app = self._validated(email="dbl@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        head = app.with_user(self.users["pedagogy"])
        first = head.action_his_acad_prepare_sheet()["res_id"]
        self.env["his.acad.sheet"].browse(first).with_user(self.users["pedagogy"]).action_submit()
        self.assertEqual(head.action_his_acad_prepare_sheet()["res_id"], first)

    def test_need_with_an_open_offer_is_not_cancelled(self):
        need, app = self._validated(email="ndo@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        app.with_user(self.users["hr"]).action_his_acad_prepare_sheet()
        sheet = self._send_offer(self.env["his.acad.sheet"].search([("applicant_id", "=", app.id)]))
        with self.assertRaises(UserError):
            need.with_user(self.users["pedagogy"]).action_cancel(reason="Closed")
        self._hr(sheet).action_revise()
        need.with_user(self.users["pedagogy"]).action_cancel(reason="Closed")
        self.assertEqual(need.state, "cancelled")

    def test_faculty_affairs_record_an_answer_given_by_phone(self):
        yes, no = self._send_offer(self._draft()), self._send_offer(self._draft(email="o3@example.dz"))
        self._hr(yes).action_record_accept()
        self.assertEqual((yes.state, self._contracts(yes.person_id).state), ("accepted", "created"))
        action = self._hr(no).action_open_record_decline()
        wizard = self.env[action["res_model"]].with_user(self.users["hr"]).with_context(**action["context"])
        wizard.create({"reason": "Moved abroad"}).action_confirm()
        self.assertEqual((no.state, no.sudo().answer_reason), ("declined", "Moved abroad"))

    def test_cancelled_contract_allows_a_new_offer(self):
        sheet = self._send_offer(self._draft(), accept=True)
        with self.assertRaises(UserError):
            self._hr(sheet).action_offer_again()
        contract = self._contracts(sheet.person_id)
        contract.with_user(self.users["hr"]).action_cancel(reason="Wrong rate")
        new = self.env["his.acad.sheet"].browse(self._hr(sheet).action_offer_again()["res_id"])
        self.assertEqual((new.state, new.person_id, new.line_ids.module_id), ("draft", sheet.person_id, self.mod_a))
        self.assertEqual(sheet.line_ids.contract_id, contract, "the old sheet keeps its history")

    def test_form_prices_a_line(self):
        sheet = self._priced()
        with Form(self._hr(sheet)) as form, form.line_ids.edit(0) as line:
            line.hourly_rate = 4100
            line.rate_reason = "Agreed"
        self.assertEqual(sheet.line_ids.sudo().hourly_rate, 4100)

    def test_replies_reach_the_sender(self):
        self.users["hr"].sudo().email = "fa@example.dz"
        sheet = self._send_offer(self._draft())
        mail = self.env["mail.mail"].sudo().search([("attachment_ids.name", "=", f"HR-03_{sheet.offer_number}.pdf")])
        self.assertIn("fa@example.dz", mail.reply_to)
        self.assertFalse(mail.model)

    def test_numbers_follow_the_semester(self):
        first, second = self._send_offer(self._draft()), self._send_offer(self._draft(email="o2@example.dz"))
        letter = "F" if self.semester.season == "fall" else "S"
        prefix = f"{letter}{self.semester.date_start.year % 100:02d}ODT-"
        self.assertEqual([first.offer_number, second.offer_number], [f"{prefix}1", f"{prefix}2"])
        season = "spring" if self.semester.season == "fall" else "fall"
        other = self.semester.copy({"season": season, "academic_year": "2041-2042"})
        self._hr(second).action_revise()
        self._hr(second).semester_id = other
        self._send_offer(second)
        self.assertEqual(second.offer_number[0], "S" if season == "spring" else "F")
        self.assertTrue(second.offer_number.endswith("ODT-1"), second.offer_number)

    def test_document_labels(self):
        sheet = self._priced().sudo()
        self.assertIn("3 600", sheet.rate_sentence)
        self.assertEqual(sheet.total_amount_label, "64 800.00")
        sheet.line_ids.copy({"hourly_rate": 2500, "sheet_id": sheet.id})
        self.assertNotIn("600", sheet.rate_sentence, "several rates: the clause points to the table")

    def test_new_offer_is_prepared_once(self):
        sheet = self._send_offer(self._draft(), accept=True)
        self._contracts(sheet.person_id).with_user(self.users["hr"]).action_cancel(reason="Wrong rate")
        new = self.env[sheet._name].browse(self._hr(sheet).action_offer_again()["res_id"])
        self.assertFalse(self._hr(sheet).can_offer_again)
        with self.assertRaisesRegex(UserError, "already exists"):
            self._hr(sheet).action_offer_again()
        new.sudo().unlink()
        self.assertTrue(self._hr(sheet).can_offer_again)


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

    def test_change_offer_page_says_what_it_replaces(self):
        """Final review I5: the teacher sees which module a change offer replaces."""
        person = self._person(name="Page Change")
        person.email = "page.change@example.dz"
        accepted = self._sheet(person)
        self._make(accepted)
        action = accepted.with_user(self.users["pedagogy"]).action_change_modules()
        change = self.env["his.acad.sheet"].browse(action["res_id"])
        change.with_user(self.users["pedagogy"]).write(
            {
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "module_id": self.mod_a.id,
                            "mode": "classroom",
                            "hours_lecture": 3,
                            "weeks": 12,
                            "replaces_line_id": accepted.line_ids.id,
                        },
                    )
                ]
            }
        )
        self._send_offer(change)
        page = self.url_open(f"/his/acad/offer/{change.sudo().offer_token}").text
        self.assertIn("Change to your teaching", page)
        self.assertIn("Replaces", page)
        self.assertIn("18 h", page)

    def test_answer_that_fails_records_nothing(self):
        """Follow-ups 2026-12-17: a failure while recording the answer leaves the offer waiting."""
        Contract = type(self.env["his.acad.contract"])
        with (
            patch.object(Contract, "_his_from_lines", side_effect=RuntimeError("printer down")),
            self.assertLogs("odoo.addons.his_hr_academic.controllers.offer", level="ERROR"),
        ):
            page = self._answer(answer="accept")
        self.assertEqual(page.status_code, 200)
        self.assertIn("could not be recorded", page.text)
        self.sheet.invalidate_recordset()
        self.assertEqual(self.sheet.state, "sent")
        self.assertIn("o_his_offer_accepted", self._answer(answer="accept").text, "the link still works")

    def test_concurrent_answer_is_retried_not_reported(self):
        """Final review I1: a lock conflict (a double click) goes to Odoo's retry; the teacher never
        reads "could not be recorded" for an answer that was recorded."""
        Contract = type(self.env["his.acad.contract"])
        original = Contract._his_from_lines
        calls = []

        def busy_once(records, lines):
            calls.append(1)
            if len(calls) == 1:
                raise ConcurrencyError("the sheet is being answered by another request")
            return original(records, lines)

        with patch.object(Contract, "_his_from_lines", busy_once):
            page = self._answer(answer="accept")
        self.assertNotIn("could not be recorded", page.text)
        self.assertIn("o_his_offer_accepted", page.text)
        self.assertEqual(len(calls), 2)

    def test_http_accept_of_a_change_reprints(self):
        person = self._person(name="Page Reprint")
        person.email = "page.reprint@example.dz"
        accepted = self._sheet(person)
        contract = self._make(accepted)
        contract.with_user(self.users["hr"]).action_check()
        contract.sudo().state = "complete"
        contract.with_user(self.users["hr"]).action_generate()
        old_pdf = contract.pdf_id
        action = accepted.with_user(self.users["pedagogy"]).action_change_modules()
        change = self.env["his.acad.sheet"].browse(action["res_id"])
        change.with_user(self.users["pedagogy"]).write(
            {"line_ids": [(0, 0, {"module_id": self.mod_b.id, "mode": "classroom", "hours_lecture": 1.5, "weeks": 12})]}
        )
        self._send_offer(change)
        self.url = f"/his/acad/offer/{change.sudo().offer_token}"
        self.assertIn("o_his_offer_accepted", self._answer(answer="accept").text)
        contract.invalidate_recordset()
        self.assertEqual(contract.state, "generated")
        self.assertNotEqual(contract.pdf_id, old_pdf)
        self.assertEqual(change.line_ids.contract_id, contract)

    def test_accept_from_the_page(self):
        page = self._answer(answer="accept")
        self.assertIn("o_his_offer_accepted", page.text)
        self.assertEqual(self.sheet.state, "accepted")
        self.assertEqual(self._contracts(self.sheet.person_id).state, "created")

    def test_returning_teacher_accepts_in_the_senders_company(self):
        """The public request has its own company and no rights: the contract, the employee's new
        version and the badge follow the sheet."""
        past = self.semester.copy(
            {"academic_year": "2011-2012", "date_start": "2012-02-01", "date_end": "2012-06-30", "season": "spring"}
        )
        person = self._person(name="Returning Teacher")
        person.email = "back@example.dz"
        self._make(self._sheet(person, semester=past))
        sheet = self._sheet(person)
        sheet.write({"state": "draft", "source": "renewal"})
        self._send_offer(sheet)
        company = self.env["res.company"].create({"name": "Other HIS company"})
        sheet.sudo().company_id = company
        self.url = f"/his/acad/offer/{sheet.sudo().offer_token}"
        self.assertIn("o_his_offer_accepted", self._answer(answer="accept").text)
        contract = self._contracts(person).filtered(lambda c: c.semester_id == self.semester)
        self.assertEqual((len(contract), contract.company_id), (1, company))

    def test_decline_needs_a_reason(self):
        self._answer(answer="decline", reason="  ")
        self.assertEqual(self.sheet.state, "sent")
        page = self._answer(answer="decline", reason="Not available")
        self.assertIn("o_his_offer_declined", page.text)
        self.assertEqual((self.sheet.state, self.sheet.sudo().answer_reason), ("declined", "Not available"))

    def test_old_or_unknown_link(self):
        self.sheet.with_user(self.users["hr"]).action_revise()
        for url in (self.url, "/his/acad/offer/nothing"):
            page = self.url_open(url)
            self.assertEqual(page.status_code, 404)
            self.assertIn("o_his_offer_invalid", page.text)
        self.assertEqual(self.url_open(self.url + "/pdf").status_code, 404)
