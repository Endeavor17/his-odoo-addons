from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, tagged

from .common import HisGpecCase


@tagged("post_install", "-at_install")
class TestJobSheet(HisGpecCase):
    def test_talent_first_version_current(self):
        sheet = self._first_sheet()
        self.assertEqual((sheet.version, sheet.state), (1, "current"))
        self.assertEqual(self.job_g.his_sheet_id, sheet)

    def test_talent_writes_the_first_sheet_on_screen(self):
        """La fiche nait « en vigueur », et une fiche en vigueur est verrouillee : l'ecran l'etait des l'ouverture."""
        form = Form(self.Sheet.with_user(self.talent_user))
        self.assertFalse(self.Sheet.new({}).display_name)
        form.job_id = self.job_g
        form.missions = "<p>Count things</p>"
        form.scope = "Stocks"
        sheet = form.save()
        self.assertEqual((sheet.version, sheet.state, sheet.scope), (1, "current", "Stocks"))
        self.assertFalse(sheet.his_can_edit)  # validee : on propose une nouvelle version
        self.assertFalse(self.Sheet.with_user(self.manager_user).new({"job_id": self.job_g.id}).his_can_edit)

    def test_talent_new_version_supersedes(self):
        first = self._first_sheet()
        second = self._first_sheet(missions="<p>Count more</p>")
        self.assertEqual((first.state, second.state, second.version), ("superseded", "current", 2))

    def test_manager_proposes_and_talent_validates(self):
        first = self._first_sheet()
        draft = self.Sheet.with_user(self.manager_user).his_propose(self.job_g)
        self.assertEqual(draft.state, "draft")
        self.assertIn("Count things", draft.missions)
        draft.write({"missions": "<p>Count and report</p>", "reason": "Reporting moved to this job"})
        draft.action_submit()
        self.assertEqual(draft.state, "proposed")
        self.assertTrue(draft.sudo().activity_ids.filtered(lambda a: a.user_id == self.talent_user))
        self._as(draft, self.talent_user).action_validate()
        self.assertEqual((draft.state, draft.version, first.state), ("current", 2, "superseded"))
        self.assertFalse(draft.sudo().activity_ids)
        self.assertEqual(draft.decided_by_id, self.talent_user)

    def test_submit_needs_reason(self):
        self._first_sheet()
        draft = self.Sheet.with_user(self.manager_user).his_propose(self.job_g)
        with self.assertRaises(UserError):
            draft.action_submit()

    def test_refuse_keeps_current(self):
        first = self._first_sheet()
        draft = self.Sheet.with_user(self.manager_user).his_propose(self.job_g)
        draft.write({"reason": "Why not"})
        draft.action_submit()
        wiz = (
            self.env["his.hr.job.sheet.refuse"]
            .with_user(self.talent_user)
            .create({"sheet_id": draft.id, "reason": "Not now"})
        )
        wiz.action_confirm()
        self.assertEqual((draft.state, draft.refusal_reason, first.state), ("refused", "Not now", "current"))

    def test_manager_outside_team_cannot_propose(self):
        self._first_sheet()
        with self.assertRaises(AccessError):
            self.Sheet.with_user(self.receiving_user).his_propose(self.job_g)

    def test_reading(self):
        first = self._first_sheet()
        draft = self.Sheet.with_user(self.manager_user).his_propose(self.job_g)
        domain = [("job_id", "=", self.job_g.id)]
        self.env.invalidate_all()
        self.assertEqual(self.Sheet.with_user(self.employee_user).search(domain), first)
        self.assertEqual(self.Sheet.with_user(self.payroll_user).search(domain), first)
        self.assertEqual(self.Sheet.with_user(self.manager_user).search(domain), first | draft)
        self.assertEqual(self.Sheet.with_user(self.receiving_user).search(domain), first)

    def test_manager_reads_history_of_team_job(self):
        first = self._first_sheet()
        self._first_sheet(missions="<p>v2</p>")
        self.env.invalidate_all()
        self.assertIn(first, self.Sheet.with_user(self.manager_user).search([("job_id", "=", self.job_g.id)]))
        self.assertNotIn(first, self.Sheet.with_user(self.receiving_user).search([("job_id", "=", self.job_g.id)]))

    def test_write_guards(self):
        first = self._first_sheet()
        with self.assertRaises(AccessError):
            self._as(first, self.manager_user).write({"missions": "<p>x</p>"})
        with self.assertRaises(AccessError):
            self._as(first, self.employee_user).write({"missions": "<p>x</p>"})
        with self.assertRaises(AccessError):
            self.Sheet.with_user(self.manager_user).create({"job_id": self.job_g.id, "missions": "<p>x</p>"})
        draft = self.Sheet.with_user(self.manager_user).his_propose(self.job_g)
        with self.assertRaises(AccessError):
            draft.write({"state": "current"})
        draft.write({"reason": "r"})
        draft.action_submit()
        with self.assertRaises(AccessError):
            self._as(draft, self.manager_user).write({"missions": "<p>late</p>"})
        self._as(draft, self.talent_user).action_validate()
        with self.assertRaises(AccessError):
            self._as(first, self.talent_user).write({"missions": "<p>rewrite history</p>"})

    def test_holder_count(self):
        sheet = self._first_sheet()
        self.assertEqual(sheet.holder_count, 1)
