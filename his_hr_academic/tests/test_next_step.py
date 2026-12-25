from datetime import date

from odoo.tests import tagged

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
