import base64

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin

SCAN = base64.b64encode(b"%PDF-1.4 signed receipt")


@tagged("post_install", "-at_install")
class TestContractSigning(ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()

    def _convened(self, name="Signing Teacher"):
        person = self._person(name=name)
        person.email = f"{name.split()[0].lower()}@example.dz"
        contract = self._make(self._sheet(person))
        contract.sudo().write({"state": "convened", "teacher_signed_on": fields.Date.today()})
        return contract

    def _batch(self, contracts):
        contracts.with_user(self.users["hr"]).action_add_to_batch()
        return contracts.batch_id

    def test_batch_flow_signs_contracts(self):
        first, second = self._convened("Teacher One"), self._convened("Teacher Two")
        batch = self._batch(first | second)
        self.assertEqual(len(batch), 1)
        self.assertEqual((batch.state, batch.kind), ("draft", "contracts"))
        third = self._convened("Teacher Three")
        self.assertEqual(self._batch(third), batch, "the open draft batch takes the next contracts")
        batch.with_user(self.users["hr"]).action_send()
        self.assertEqual(batch.state, "sent")
        self.assertEqual(batch.sent_on, fields.Date.today())
        self.assertEqual(set(batch.contract_ids.mapped("state")), {"signing"})
        self.assertTrue(batch.activity_ids.filtered(lambda a: a.user_id == self.users["director"]))
        batch.with_user(self.users["director"]).action_return()
        self.assertEqual((batch.state, batch.returned_on), ("returned", fields.Date.today()))
        self.assertEqual(set(batch.contract_ids.mapped("state")), {"signed"})
        self.assertEqual(first.date_signed, fields.Date.today())
        self.assertIn("Signed", first.sudo().his_step_ids.mapped("step"))
        new = self._batch(self._convened("Teacher Four"))
        self.assertNotEqual(new, batch, "a sent batch takes no more contracts")

    def test_the_teacher_signs_by_hand_first(self):
        contract = self._convened("Hand Signature")
        hr = contract.with_user(self.users["hr"])
        hr.teacher_signed_on = False
        with self.assertRaisesRegex(UserError, "Hand Signature"):
            hr.action_add_to_batch()
        with self.assertRaises(UserError):
            hr.teacher_signed_on = fields.Date.add(fields.Date.today(), days=2)
        with self.assertRaises(AccessError):
            contract.with_user(self.users["director"]).teacher_signed_on = fields.Date.today()
        hr.teacher_signed_on = fields.Date.today()
        batch = self._batch(contract)
        hr.teacher_signed_on = False
        with self.assertRaisesRegex(UserError, "Hand Signature"):
            batch.with_user(self.users["hr"]).action_send()
        hr.teacher_signed_on = fields.Date.today()
        batch.with_user(self.users["hr"]).action_send()
        with self.assertRaises(UserError):
            hr.teacher_signed_on = False

    def test_only_convened_contracts_join_a_batch(self):
        contract = self._make(self._sheet(self._person(name="Not convened")))
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).action_add_to_batch()

    def test_only_director_returns(self):
        batch = self._batch(self._convened())
        for user in (self.users["pedagogy"], self.users["director"], self.plain):
            with self.assertRaises(AccessError):
                batch.with_user(user).action_send()
        batch.with_user(self.users["hr"]).action_send()
        for user in (self.users["hr"], self.users["pedagogy"], self.plain):
            with self.assertRaises(AccessError):
                batch.with_user(user).action_return()
        with self.assertRaises(UserError):
            self.env["his.acad.batch"].with_user(self.users["hr"]).create({"kind": "contracts"}).action_send()

    def test_batch_fields_not_writable_by_hand(self):
        batch = self._batch(self._convened())
        for vals in ({"state": "returned"}, {"returned_on": "2027-01-01"}):
            with self.assertRaises(AccessError):
                batch.with_user(self.users["hr"]).write(vals)

    def _signed(self):
        contract = self._convened()
        batch = self._batch(contract)
        batch.with_user(self.users["hr"]).action_send()
        batch.with_user(self.users["director"]).action_return()
        return contract

    def test_copies_need_three_ticks(self):
        contract = self._signed()
        hr = contract.with_user(self.users["hr"])
        hr.write({"copy_ministry": True, "copy_teacher": True})
        with self.assertRaises(UserError):
            hr.action_copies()
        hr.write({"copy_file": True})
        hr.action_copies()
        self.assertEqual(contract.state, "copies")

    def test_notify_mails_teacher(self):
        contract = self._signed()
        contract.sudo().write({"copy_ministry": True, "copy_teacher": True, "copy_file": True, "state": "copies"})
        contract.with_user(self.users["hr"]).action_notify()
        self.assertEqual(contract.state, "notified")
        mail = self._mails(contract.person_id.email)
        self.assertTrue(mail.filtered(lambda m: "/my/teaching" in m.body_html))

    def test_handed_records_paper_ack(self):
        contract = self._signed()
        contract.sudo().state = "notified"
        hr = contract.with_user(self.users["hr"])
        with self.assertRaises(UserError):
            hr.action_handed()
        hr.handover_scan = SCAN
        hr.action_handed()
        self.assertEqual(contract.state, "handed")
        ack = self.env["his.hr.acknowledgement"].search(
            [("res_model", "=", "his.acad.contract"), ("res_id", "=", contract.id)]
        )
        self.assertEqual((ack.state, ack.employee_id), ("paper", contract.employee_id))
        self.assertTrue(ack.paper_scan)
        self.assertEqual(contract.handed_on, fields.Date.today())

    def test_steps_after_signing_are_optional(self):
        contract = self._signed()
        hr = contract.with_user(self.users["hr"])
        hr.copy_teacher = True  # the boxes stay open after signing
        hr.action_notify()
        self.assertEqual(contract.state, "notified")
        hr.copy_ministry = True
        other = self._signed_named("Straight Handover")
        other_hr = other.with_user(self.users["hr"])
        other_hr.handover_scan = SCAN
        other_hr.action_handed()
        self.assertEqual(other.state, "handed")
        other_hr.copy_file = True

    def _signed_named(self, name):
        contract = self._convened(name)
        batch = self._batch(contract)
        batch.with_user(self.users["hr"]).action_send()
        batch.with_user(self.users["director"]).action_return()
        return contract

    def test_wrong_state_transitions_refused(self):
        contract = self._convened()
        hr = contract.with_user(self.users["hr"])
        for method in ("action_copies", "action_notify", "action_handed"):
            with self.assertRaises(UserError):
                getattr(hr, method)()
        for user in (self.users["pedagogy"], self.users["director"]):
            with self.assertRaises(AccessError):
                contract.with_user(user).action_add_to_batch()

    def test_cancelled_contract_leaves_its_batch(self):
        kept, dropped = self._convened("Kept One"), self._convened("Dropped One")
        batch = self._batch(kept | dropped)
        self._reason(dropped, "action_cancel", "Wrong teacher", self.users["hr"])
        self.assertFalse(dropped.batch_id)
        batch.with_user(self.users["hr"]).action_send()
        batch.with_user(self.users["director"]).action_return()
        self.assertEqual((kept.state, dropped.state), ("signed", "cancelled"))
        self.assertFalse(dropped.date_signed)

    def test_batch_send_refuses_non_convened_contracts(self):
        contract = self._convened("Late Change")
        batch = self._batch(contract)
        contract.sudo().state = "complete"
        with self.assertRaises(UserError):
            batch.with_user(self.users["hr"]).action_send()

    def test_batch_create_with_contracts_refused(self):
        contract = self._convened("Rpc Batch")
        with self.assertRaises(AccessError):
            self.env["his.acad.batch"].with_user(self.users["hr"]).create(
                {"kind": "contracts", "contract_ids": [(6, 0, contract.ids)]}
            )

    def test_copies_and_scan_locked_outside_their_state(self):
        contract = self._convened("Locked Copies")
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).copy_file = True
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).handover_scan = SCAN

    def test_faculty_affairs_opens_handover_receipt(self):
        contract = self._signed()
        contract.sudo().state = "notified"
        contract.with_user(self.users["hr"]).handover_scan = SCAN
        contract.with_user(self.users["hr"]).action_handed()
        self.env.invalidate_all()
        ack = contract.with_user(self.users["hr"]).handover_ack_id
        self.assertTrue(ack.read(["name", "state"]))

    def test_batch_and_badge_steps_are_logged(self):
        contract = self._convened("Logged One")
        self._batch(contract)
        self.assertIn("Added to the signing batch", contract.sudo().his_step_ids.mapped("step"))

    def test_signed_contract_cannot_be_cancelled(self):
        contract = self._signed()
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).action_cancel(reason="Too late")
