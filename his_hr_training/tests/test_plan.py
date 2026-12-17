from datetime import datetime

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisTrainingCase


@tagged("post_install", "-at_install")
class TestPlan(HisTrainingCase):
    def _plan(self, budget=200000, cost=150000):
        plan = (
            self.env["his.hr.training.plan"]
            .with_user(self.training_user)
            .create(
                {
                    "year": 2027,
                    "budget": budget,
                    "line_ids": [
                        (0, 0, {"name": "Excel", "theme_id": self.theme.id, "quarter": "2", "estimated_cost": cost})
                    ],
                }
            )
        )
        return plan

    def _acts(self, record, user):
        return record.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def test_submit_over_budget_refused(self):
        plan = self._plan(budget=100000, cost=150000)
        with self.assertRaises(UserError):
            plan.action_submit()
        plan.budget = 0
        with self.assertRaises(UserError):
            plan.action_submit()
        plan.budget = 150000
        plan.action_submit()
        self.assertEqual(plan.state, "submitted")
        self.assertEqual(str(plan.decision_due), "2027-03-12")
        self.assertTrue(self._acts(plan, self.head_user))

    def test_both_approvals_needed(self):
        plan = self._plan()
        plan.action_submit()
        with self.assertRaises(AccessError):
            plan.with_user(self.training_user).action_approve()
        plan.with_user(self.head_user).action_approve()
        self.assertEqual(plan.state, "submitted")
        self.assertEqual(plan.head_approved_by_id, self.head_user)
        plan.with_user(self.director_user).action_approve()
        self.assertEqual(plan.state, "approved")
        self.assertEqual(plan.director_approved_by_id, self.director_user)

    def test_refuse_needs_reason(self):
        plan = self._plan()
        plan.action_submit()
        with self.assertRaises(UserError):
            plan.with_user(self.director_user).action_refuse(" ")
        plan.with_user(self.director_user).action_refuse("Too expensive")
        self.assertEqual(plan.state, "refused")
        plan.action_reset()
        self.assertEqual(plan.state, "draft")

    def test_line_after_approval_is_outside_plan(self):
        plan = self._plan()
        self.assertFalse(plan.line_ids.outside_plan)
        plan.action_submit()
        plan.with_user(self.head_user).action_approve()
        plan.with_user(self.director_user).action_approve()
        line = (
            self.env["his.hr.training.plan.line"]
            .with_user(self.training_user)
            .create({"plan_id": plan.id, "name": "Word", "estimated_cost": 10000})
        )
        self.assertTrue(line.outside_plan)

    def test_need_planned_when_attached(self):
        plan = self._plan()
        need = (
            self.env["his.hr.training.need"]
            .with_user(self.training_user)
            .create({"name": "Excel", "employee_id": self.employee.id})
        )
        need.plan_line_id = plan.line_ids
        self.assertEqual(need.state, "planned")
        need.plan_line_id = False
        self.assertEqual(need.state, "open")

    def test_plan_deadline_reminder_then_escalation(self):
        plan = self._plan()
        plan.action_submit()
        plan.with_user(self.head_user).action_approve()
        Plan = self.env["his.hr.training.plan"]
        before = len(self._acts(plan, self.director_user))
        Plan._cron_his_training(now=datetime(2027, 3, 12, 6, 0))
        self.assertTrue(plan.reminded)
        self.assertEqual(len(self._acts(plan, self.director_user)), before + 1)
        self.assertFalse(self._acts(plan, self.head_user))
        Plan._cron_his_training(now=datetime(2027, 3, 13, 6, 0))
        self.assertTrue(plan.escalated)
        self.assertEqual(len(self._acts(plan, self.director_user)), before + 2)
        Plan._cron_his_training(now=datetime(2027, 3, 14, 6, 0))
        self.assertEqual(len(self._acts(plan, self.director_user)), before + 2)

    def test_quarterly_review_activity(self):
        plan = self._plan()
        plan.action_submit()
        plan.with_user(self.head_user).action_approve()
        plan.with_user(self.director_user).action_approve()
        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 31, 6, 0))
        self.assertFalse(self._acts(plan, self.training_user))
        Plan._cron_his_training(now=datetime(2027, 4, 1, 6, 0))
        Plan._cron_his_training(now=datetime(2027, 4, 1, 18, 0))
        self.assertEqual(len(self._acts(plan, self.training_user)), 1)

    def test_create_session_from_line(self):
        plan = self._plan()
        action = plan.line_ids.action_create_session()
        ctx = action["context"]
        self.assertEqual(ctx["default_his_plan_line_id"], plan.line_ids.id)
        self.assertEqual(ctx["default_event_type_id"], self.training_type.id)

    def test_plan_moves_through_its_buttons(self):
        plan = self._plan()
        for vals in ({"state": "approved"}, {"head_approved_by_id": self.head_user.id}):
            with self.assertRaises(AccessError, msg=str(vals)), self.cr.savepoint():
                plan.with_user(self.training_user).write(vals)
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.env["his.hr.training.plan"].with_user(self.training_user).create(
                {"year": 2031, "budget": 1000, "state": "approved"}
            )
        with self.assertRaises(AccessError), self.cr.savepoint():
            plan.line_ids.with_user(self.training_user).write({"outside_plan": True})
        plan.with_user(self.training_user).action_submit()
        self.assertEqual(plan.state, "submitted")
