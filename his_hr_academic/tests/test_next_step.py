import re
from datetime import date

from odoo.tests import HttpCase, tagged

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin
from .test_renewal import RenewalMixin

STEPS = ("answer", "decision", "offer", "contract", "signature")
YES = {"state": "answered", "continue_wish": "yes", "answered_on": "2026-12-20", "answered_at": "2026-12-20 10:00:00"}
NO = {**YES, "continue_wish": "no"}


@tagged("post_install", "-at_install")
class TestNextStep(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase):
    """Where the teacher stands on the way to the next contract (spec 2026-12-25, section 3)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls.person = cls._person(cls, "Etape Enseignant")

    def _renewal(self, **vals):
        return (
            self.env["his.acad.renewal"]
            .sudo()
            .create(
                {
                    "person_id": self.person.id,
                    "semester_id": self.semester.id,
                    "next_semester_id": self.next_semester.id,
                    **vals,
                }
            )
        )

    def _offer(self, state="accepted", **vals):
        sheet = self._sheet(self.person, semester=self.next_semester)
        sheet.write({"state": state, "source": "renewal", **vals})
        return sheet

    def _contract(self, state, sheet=None, **vals):
        contract = self._make(sheet or self._offer())
        contract.write({"state": state, **vals})
        return contract

    def _assert_step(self, renewal, note, current=None, done=(), missing=(), without=()):
        """The sentence and every step: `current` alone is current, those before it done, those after to come."""
        renewal.invalidate_recordset()
        path = renewal._his_next_step()
        self.assertTrue(path, note)
        expected = []
        if current or done:
            keys = [key for key in STEPS if key not in without]
            at = len(keys) if done == "all" else keys.index(current)
            marks = ["done" if i < at else "current" if i == at else "next" for i in range(len(keys))]
            expected = [(key, "missing" if key in missing else mark) for key, mark in zip(keys, marks, strict=True)]
        self.assertEqual((path["note"], path["steps"]), (note, expected))

    def test_answer(self):
        renewal = self._renewal()
        self._assert_step(renewal, "answer", "answer")
        self._assert_step(renewal.with_context(his_acad_today=date(2027, 6, 21)), "no_answer")

    def test_decision(self):
        self._assert_step(self._renewal(**YES), "decision", "decision")

    def test_offer_in_preparation_then_sent(self):
        renewal = self._renewal(**{**YES, "state": "continue"})
        self._assert_step(renewal, "offer", "offer")
        sheet = self._offer("draft")
        for state in ("draft", "priced", "to_validate", "validated"):
            sheet.state = state
            self._assert_step(renewal, "offer", "offer")
        sheet.state = "sent"
        self._assert_step(renewal, "offer_sent", "offer")
        sheet.state = "declined"
        self._assert_step(renewal, "declined")

    def test_contract_until_signed(self):
        renewal = self._renewal(**{**YES, "state": "assigned"})
        sheet = self._offer()
        self._assert_step(renewal, "contract", "contract")
        contract = self._contract("created", sheet)
        for state in ("created", "checked", "sent", "documents", "complete"):
            contract.state = state
            self._assert_step(renewal, "contract", "contract")
        for state in ("generated", "convened"):
            contract.write({"state": state, "teacher_signed_on": False})
            self._assert_step(renewal, "to_sign", "signature")
            contract.teacher_signed_on = "2027-01-10"
            self._assert_step(renewal, "signed_by_you", "signature")
        contract.write({"state": "signing", "teacher_signed_on": False})
        self._assert_step(renewal, "signed_by_you", "signature")
        for state in ("signed", "copies", "notified", "handed"):
            contract.state = state
            self._assert_step(renewal, "signed", done="all")

    def test_an_offer_or_contract_comes_before_the_renewals_own_state(self):
        for vals in ({}, YES, {**YES, "state": "ended"}):
            with self.subTest(vals=vals), self.env.cr.savepoint() as savepoint:
                renewal = self._renewal(**vals)
                missing = () if vals else ("answer",)
                sheet = self._offer("sent")
                self._assert_step(renewal, "offer_sent", "offer", missing=missing)
                sheet.state = "accepted"
                self._contract("documents", sheet)
                self._assert_step(renewal, "contract", "contract", missing=missing)
                savepoint.rollback()

    def test_the_way_stops(self):
        renewal = self._renewal(**{**YES, "state": "ended"})
        for state in ("ended", "collected", "archived"):
            renewal.state = state
            self._assert_step(renewal, "ended")

    def test_cancelled_contract_then_a_new_offer(self):
        renewal = self._renewal(**{**YES, "state": "assigned"})
        sheet = self._offer()
        self._contract("cancelled", sheet)
        self._assert_step(renewal, "cancelled")
        sheet.replaced_by_id = self._offer("draft")
        self._assert_step(renewal, "offer", "offer")

    def test_no_never_shows_the_steps(self):
        renewal = self._renewal(**NO)
        self._assert_step(renewal, "no")
        sheet = self._offer("sent")
        self._assert_step(renewal, "offer_sent")
        sheet.state = "draft"
        self._assert_step(renewal, "no")
        renewal.state = "continue"
        self._assert_step(renewal, "no_confirmed")
        sheet.state = "declined"
        self._assert_step(renewal, "declined")
        sheet.state = "accepted"
        contract = self._contract("documents", sheet)
        self._assert_step(renewal, "no_confirmed")
        contract.state = "cancelled"
        self._assert_step(renewal, "cancelled")
        renewal.state = "ended"
        self._assert_step(renewal, "ended")

    def test_decided_without_an_answer(self):
        self._assert_step(self._renewal(state="continue"), "offer", "offer", missing=("answer",))

    def test_the_least_advanced_contract_counts(self):
        renewal = self._renewal(**{**YES, "state": "assigned"})
        self._contract("signed")
        self._assert_step(renewal, "signed", done="all")
        change = self._offer("sent", source="change")
        self._assert_step(renewal, "signed", done="all")
        change.state = "accepted"
        amendment = self._contract("created", change)
        self.assertEqual(amendment.kind, "hr06")
        self._assert_step(renewal, "contract", "contract")

    def test_flp_sheets_are_not_offers(self):
        renewal = self._renewal(**{**YES, "state": "continue"})
        offer = self._offer("sent")
        flp = self._offer(source="flp")
        contract = self._contract("documents", flp)
        self._assert_step(renewal, "offer_sent", "offer")
        offer.unlink()
        self._assert_step(renewal, "contract", "contract", without=("offer",))
        contract.state = "cancelled"
        self._assert_step(renewal, "cancelled")

    def test_a_file_only_his_knows_of_promises_nothing(self):
        """An FLP row names a teacher and opens a contract file before anybody decided."""
        contract = self._contract("created", self._offer(source="flp"))
        renewal = self._renewal(**NO)
        self._assert_step(renewal, "no")
        renewal.state = "ended"
        self._assert_step(renewal, "ended")
        renewal.write(YES)
        self._assert_step(renewal, "decision", "decision")
        contract.state = "documents"  # the teacher sees it and was asked for documents
        self._assert_step(renewal, "contract", "contract", without=("offer",))

    def test_no_card_once_the_teacher_is_back_later(self):
        renewal = self._renewal(**{**YES, "state": "ended"})
        later = self.env["his.academic.semester"].create(
            {"academic_year": "2027-2028", "season": "spring", "date_start": "2028-02-05", "date_end": "2028-06-30"}
        )
        sheet = self._sheet(self.person, semester=later)
        sheet.state = "draft"
        self._assert_step(renewal, "ended")
        sheet.state = "accepted"
        self.assertFalse(renewal._his_next_step())

    def test_no_card_without_a_next_semester(self):
        self.assertFalse(self._renewal(next_semester_id=False)._his_next_step())


@tagged("post_install", "-at_install")
class TestTeacherSpace(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase, HttpCase):
    """/my/teaching: the path, and no empty box."""

    UNLINKED = "No teaching file is linked to your account yet."
    BOXES = ("o_his_contracts", "o_his_attestations", "o_his_file", "o_his_sheets")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls.semester.renewal_deadline = "2099-06-20"  # the portal compares with today
        cls.person = cls._person(cls, "Espace Enseignant")
        cls._portal_login(cls.person)
        cls.renewal = (
            cls.env["his.acad.renewal"]
            .sudo()
            .create(
                {"person_id": cls.person.id, "semester_id": cls.semester.id, "next_semester_id": cls.next_semester.id}
            )
        )

    @classmethod
    def _portal_login(cls, person, login="espace@example.dz"):
        return (
            cls.env["res.users"]
            .sudo()
            .with_context(no_reset_password=True)
            .create(
                {
                    "login": login,
                    "password": "Espace-Renew-2027",
                    "partner_id": person.partner_id.id,
                    "group_ids": [(6, 0, cls.env.ref("base.group_portal").ids)],
                }
            )
        )

    def _page(self, url="/my/teaching"):
        self.authenticate("espace@example.dz", "Espace-Renew-2027")
        page = self.url_open(url)
        self.assertEqual(page.status_code, 200)
        return page.text

    def _section(self, page, name):
        found = re.search(rf'<section class="his-card {name}">.*?</section>', page, re.S)
        return found.group(0) if found else ""

    def test_only_an_open_form(self):
        page = self._page()
        self.assertNotIn(self.UNLINKED, page)
        if "website" in self.env:  # le bandeau de his_website porte le nom de l'enseignant
            self.assertRegex(page, r'(?s)class="his-web-band".*?<p>Espace Enseignant</p>')
        self.assertTrue(self._section(page, "o_his_todo"))
        path = self._section(page, "o_his_path")
        self.assertEqual(re.findall(r'<li class="is-(\w+)"', path), ["current", "next", "next", "next", "next"])
        self.assertEqual(path.count('aria-current="step"'), 1)
        self.assertNotIn("/my/teaching/renewal/", path, "the form is opened from To do")
        self.assertTrue(self._section(page, "o_his_expect"))
        for box in self.BOXES:
            self.assertNotIn(box, page)

    def test_after_a_no(self):
        self.renewal.write(NO)
        page = self._page()
        path = self._section(page, "o_his_path")
        self.assertNotIn("his-steps", path)
        self.assertIn("Change my answer", path)
        self.assertIn(f"/my/teaching/renewal/{self.renewal.id}", path)
        self.assertNotIn("o_his_expect", page, "no contract is announced after a no")

    def test_an_answer_that_no_longer_changes(self):
        self.renewal.write({**YES, "state": "continue"})
        path = self._section(self._page(), "o_his_path")
        self.assertIn("View my answer", path)
        self.assertNotIn("Change my answer", path)

    def test_boxes_come_with_their_content(self):
        self.renewal.write({**YES, "state": "assigned"})
        sheet = self._sheet(self.person, semester=self.next_semester)
        contract = self._make(sheet)
        contract.state = "documents"
        page = self._page()
        self.assertIn(contract.name, self._section(page, "o_his_contracts"))
        self.assertIn(self.mod_a.name, self._section(page, "o_his_sheets"))
        self.assertNotIn("o_his_attestations", page)
        self.assertNotIn("o_his_expect", page)

    def test_what_waits_in_todo_is_said_once_and_only_then(self):
        self.renewal.write({**YES, "state": "assigned"})
        contract = self._make(self._sheet(self.person, semester=self.next_semester))
        contract.write({"state": "checked"})
        contract.action_send()
        self.assertIn("o_his_waiting", self._section(self._page(), "o_his_path"))
        pieces = contract.employee_id.his_document_ids.filtered("type_id.his_academic")
        pieces.write({"file": "iVBORw0KGgo=", "file_name": "p.png", "state": "accepted"})
        page = self._page()
        self.assertNotIn("o_his_waiting", self._section(page, "o_his_path"))
        self.assertTrue(self._section(page, "o_his_file"))

    def test_older_answers(self):
        older = self.env["his.academic.semester"].create(
            {"academic_year": "2025-2026", "season": "spring", "date_start": "2026-02-01", "date_end": "2026-06-30"}
        )
        self.renewal.write(YES)
        older.renewal_deadline = "2099-01-15"
        latest = self.renewal.create(
            {"semester_id": older.id, "next_semester_id": self.semester.id, "person_id": self.person.id}
        )
        # The latest opened keeps the card, whatever the semesters.
        page = self._page()
        self.assertIn(f"/my/teaching/renewal/{latest.id}", self._section(page, "o_his_todo"))
        self.assertIn(f"/my/teaching/renewal/{self.renewal.id}", self._section(page, "o_his_earlier"))

    def test_an_account_without_a_teaching_file(self):
        self.person.sudo().partner_id = self.env["res.partner"].create({"name": "Elsewhere"})
        page = self._page()
        self.assertIn(self.UNLINKED, page)
        self.assertNotIn("o_his_expect", page)
        self.assertNotIn("o_his_path", page)

    def test_renewal_page_shows_the_path_once_answered(self):
        url = f"/my/teaching/renewal/{self.renewal.id}"
        self.assertNotIn("o_his_path", self._page(url))
        self.renewal.write(YES)
        path = self._section(self._page(url), "o_his_path")
        self.assertIn('aria-current="step"', path)
        self.assertNotIn("Change my answer", path, "the form is right below")
