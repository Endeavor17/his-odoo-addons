import base64
from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisEvaluationCase


@tagged("post_install", "-at_install")
class TestEvaluationSignature(HisEvaluationCase):
    def _shared(self, employee=None, user=None, recs=(("coaching", "Public speaking"),)):
        ev = self._start(employee)
        if ev.state == "self":
            self._self_done(ev, user)
        ev = self._hr_done(self._manager_done(ev, recs=recs))
        ev.private_id.sudo().write({"renewal": "end", "renewal_comment": "Confidential renewal note"})
        ev.review_id.sudo().opinion = "Confidential HR opinion"
        self._as(ev, self.head_user).action_validate()
        return ev

    def test_sign_requires_choice(self):
        ev = self._shared()
        with self.assertRaises(UserError):
            self._as(ev, self.employee_user).action_sign()

    def test_sign_in_odoo(self):
        ev = self._shared()
        mine = self._as(ev, self.employee_user)
        mine.write({"employee_agrees": "agree", "employee_comment": "Fair and useful."})
        mine.action_sign()
        self.assertEqual(ev.state, "done")
        self.assertEqual(ev.signed_by_id, self.employee_user)
        self.assertTrue(ev.signed_pdf)
        self.assertTrue(ev.signed_on)
        self.assertFalse(self._acts(ev, self.employee_user))
        lines = self.env["hr.resume.line"].search([("employee_id", "=", self.employee.id)])
        line = lines.filtered(lambda r: "2027" in r.name)
        self.assertEqual(len(line), 1)
        for label in ("Meets Expectations", "Exceeds", "Insufficient", "Needs Improvement", "3"):
            self.assertNotIn(label, line.name.replace("2027", ""))

    def test_only_employee_signs(self):
        ev = self._shared()
        ev.sudo().employee_agrees = "agree"
        with self.assertRaises(AccessError):
            self._as(ev, self.manager_user).action_sign()
        with self.assertRaises(AccessError):
            self._as(ev, self.admin_user).action_sign()

    def test_disagree_tasks_head(self):
        ev = self._shared()
        mine = self._as(ev, self.employee_user)
        mine.write({"employee_agrees": "disagree", "employee_comment": "The rating ignores my project."})
        mine.action_sign()
        self.assertEqual(ev.state, "done")
        self.assertTrue(self._acts(ev, self.head_user))

    def test_pdf_hides_confidential(self):
        ev = self._shared()
        ev.sudo().write({"employee_agrees": "agree", "employee_comment": "Fair and useful."})
        html = (
            self.env["ir.actions.report"]
            ._render_qweb_html("his_hr_evaluation.report_annual_evaluation", ev.ids)[0]
            .decode()
        )
        self.assertIn("Fair and useful.", html)
        self.assertIn("Public speaking", html)
        self.assertNotIn("Confidential renewal note", html)
        self.assertNotIn("Confidential HR opinion", html)

    def test_paper_path(self):
        ev = self._shared()
        admin = self._as(ev, self.admin_user)
        with self.assertRaises(UserError):
            admin.action_signed_on_paper()
        admin.write({"paper_scan": base64.b64encode(b"%PDF-1.4 scan"), "paper_scan_name": "scan.pdf"})
        with self.assertRaises(AccessError):
            self._as(ev, self.employee_user).action_signed_on_paper()
        admin.action_signed_on_paper()
        self.assertEqual(ev.state, "done")
        self.assertFalse(ev.employee_agrees, "on paper, the position is on the scan")
        self.assertTrue(
            self.env["hr.resume.line"].search([("employee_id", "=", self.employee.id), ("name", "like", "2027")])
        )

    def test_cron_unsigned(self):
        ev = self._shared()
        self.Evaluation._cron_his_evaluation(today=date(2027, 3, 18))
        self.assertFalse(self._acts(ev, self.admin_user))
        self.Evaluation._cron_his_evaluation(today=date(2027, 3, 19))
        self.Evaluation._cron_his_evaluation(today=date(2027, 3, 20))
        self.assertEqual(len(self._acts(ev, self.admin_user)), 1)

    def test_no_account_goes_to_paper(self):
        ev = self._shared(employee=self.teacher)
        self.assertEqual(len(self._acts(ev, self.admin_user)), 1)
