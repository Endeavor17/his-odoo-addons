from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase


@tagged("post_install", "-at_install")
class TestStepLog(HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Step = cls.env["his.acad.step"]
        cls.record = cls.env["res.partner"].create({"name": "Dossier enseignant (test)"})

    def test_log_records_user_date_decision_reason(self):
        line = self.Step.with_user(self.users["pedagogy"])._his_log(
            self.record, "need_validate", "rejected", reason="Module already covered"
        )
        self.assertEqual(line.user_id, self.users["pedagogy"])
        self.assertEqual(
            (line.res_model, line.res_id, line.res_name), ("res.partner", self.record.id, self.record.display_name)
        )
        self.assertEqual(
            (line.step, line.decision, line.reason), ("need_validate", "rejected", "Module already covered")
        )
        self.assertTrue(line.date)

    def test_reject_without_reason_refused(self):
        for decision in ("rejected", "on_hold"):
            for reason in (False, "", "   "):
                with self.assertRaises(UserError, msg=f"{decision}/{reason!r}"):
                    self.Step._his_log(self.record, "need_validate", decision, reason=reason)
        self.assertTrue(self.Step._his_log(self.record, "need_validate", "approved"))
        with self.assertRaises(ValueError):
            self.Step._his_log(self.record, "need_validate", "maybe")

    def test_log_survives_record_deletion(self):
        record = self.env["res.partner"].create({"name": "Supprime (test)"})
        line = self.Step._his_log(record, "sheet_send")
        record.unlink()
        self.assertTrue(line.exists())
        self.assertEqual(line.res_name, "Supprime (test)")

    def test_wizard_only_calls_whitelisted_methods(self):
        calls = []

        def reject(records, reason):
            calls.append((records.ids, reason))

        # the wizard checks write access on the target, like the button would
        self.users["hr"].group_ids = [(4, self.env.ref("base.group_partner_manager").id)]
        Partner = type(self.env["res.partner"])
        with (
            patch.object(Partner, "_his_reason_methods", ("his_test_reject",), create=True),
            patch.object(Partner, "his_test_reject", reject, create=True),
        ):
            Wizard = self.env["his.acad.reason.wizard"].with_user(self.users["hr"])
            wizard = Wizard.create(
                {"res_model": "res.partner", "res_ids": [self.record.id], "method": "his_test_reject", "reason": "Late"}
            )
            wizard.action_confirm()
            self.assertEqual(calls, [([self.record.id], "Late")])
            for method in ("unlink", "write", "_his_log"):
                bad = Wizard.create(
                    {"res_model": "res.partner", "res_ids": [self.record.id], "method": method, "reason": "x"}
                )
                with self.assertRaises(UserError, msg=method):
                    bad.action_confirm()
        self.assertTrue(self.record.exists())

    def test_step_lines_are_read_only(self):
        line = self.Step._his_log(self.record, "need_validate", "approved")
        self.env.invalidate_all()
        hr_line = line.with_user(self.users["hr"])
        self.assertEqual(hr_line.step, "need_validate")
        with self.assertRaises(AccessError):
            hr_line.write({"reason": "changed"})
        with self.assertRaises(AccessError):
            hr_line.unlink()
        with self.assertRaises(AccessError):
            self.Step.with_user(self.users["hr"]).create(
                {"res_model": "res.partner", "res_id": 1, "step": "x", "user_id": self.users["hr"].id}
            )
        with self.assertRaises(AccessError):
            line.with_user(self.plain).read(["step"])

    def test_only_faculty_affairs_reads_decisions_until_a_process_grants_more(self):
        line = self.Step._his_log(self.record, "interview_decide", "rejected", reason="Weak class management")
        self.env.invalidate_all()
        for key in ("pedagogy", "director", "quality", "campus", "integration"):
            with self.assertRaises(AccessError, msg=key):
                line.with_user(self.users[key]).read(["reason"])

    def test_wizard_refuses_bad_targets(self):
        Partner = type(self.env["res.partner"])
        Wizard = self.env["his.acad.reason.wizard"].with_user(self.users["hr"])
        with (
            patch.object(Partner, "_his_reason_methods", "action_his_reject", create=True),
            patch.object(Partner, "reject", lambda records, reason: None, create=True),
        ):
            wizard = Wizard.create(
                {"res_model": "res.partner", "res_ids": [self.record.id], "method": "reject", "reason": "x"}
            )
            with self.assertRaises(UserError, msg="a string whitelist is not a substring match"):
                wizard.action_confirm()
        unknown = Wizard.create({"res_model": "no.such.model", "res_ids": [1], "method": "x", "reason": "x"})
        with self.assertRaises(UserError):
            unknown.action_confirm()

    def test_wizard_of_another_user_is_hidden(self):
        mine = (
            self.env["his.acad.reason.wizard"]
            .with_user(self.users["hr"])
            .create({"res_model": "res.partner", "res_ids": [self.record.id], "method": "x", "reason": "mine"})
        )
        self.env.invalidate_all()
        others = self.env["his.acad.reason.wizard"].with_user(self.users["pedagogy"])
        self.assertFalse(others.search([("id", "=", mine.id)]))
