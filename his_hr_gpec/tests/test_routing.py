from datetime import date, timedelta

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisGpecCase


@tagged("post_install", "-at_install")
class TestRouting(HisGpecCase):
    def setUp(self):
        super().setUp()
        self.employee.sudo().contract_date_end = "2027-12-31"
        self._ev(self.employee, incentive="financial", renewal="end")
        self.gpec = self._prepared()
        self.review = self._review(self.gpec, self.employee)
        Action = self.env["his.hr.gpec.action"].with_user(self.talent_user)
        for kind, name in (("training", "Excel"), ("coaching", "Coach"), ("mobility", "Look at Accueil")):
            vals = {"review_id": self.review.id, "kind": kind, "name": name}
            if kind == "training":
                vals["theme_id"] = self.theme.id
            Action.create(vals)
        self._fill(self.gpec)
        self.sheet = self._to_step(self._sheet(self.gpec, self.dept_a), "decision")
        Decision = self.env["his.hr.gpec.decision"].with_user(self.director_user)
        self.recruit = Decision.create(
            {"sheet_id": self.sheet.id, "kind": "recruitment", "name": "One more analyst", "job_id": self.job_g.id}
        )
        self.train = Decision.create(
            {
                "sheet_id": self.sheet.id,
                "kind": "training",
                "name": "Excel for all",
                "theme_id": self.theme.id,
                "headcount": 4,
            }
        )

    def _line(self, kind):
        return self.review.action_ids.filtered(lambda a: a.kind == kind)

    def _decide(self):
        self._as(self.sheet, self.director_user).action_approve_all()
        self._as(self.sheet, self.director_user).action_decide()

    def test_decide_needs_every_line_decided(self):
        with self.assertRaises(UserError):
            self._as(self.sheet, self.director_user).action_decide()
        with self.assertRaises(AccessError):
            self._as(self.sheet, self.head_user).action_approve_all()

    def test_approve_all_sets_remaining(self):
        self._as(self._line("mobility"), self.director_user).decision = "rejected"
        self._as(self.sheet, self.director_user).action_approve_all()
        self.assertEqual(self._line("mobility").decision, "rejected")
        self.assertEqual(self._line("coaching").decision, "approved")

    def test_route_development_actions(self):
        self._as(self._line("mobility"), self.director_user).decision = "rejected"
        self._decide()
        self.assertEqual(self.sheet.state, "done")
        training = self._line("training").development_action_id
        self.assertEqual((training.owner_id, training.origin), (self.training_user, "gpec"))
        self.assertTrue(training.need_id)
        self.assertEqual(self._line("coaching").development_action_id.owner_id, self.manager_user)
        self.assertEqual(training.due_date, date(2027, 6, 9))
        self.assertFalse(self._line("mobility").development_action_id)

    def test_route_mobility_to_talent(self):
        self._decide()
        self.assertEqual(self._line("mobility").development_action_id.owner_id, self.talent_user)

    def test_route_incentive_task(self):
        self._decide()
        acts = self.sheet.sudo().activity_ids.filtered(lambda a: a.user_id == self.head_user)
        self.assertTrue(any("incentive" in (a.summary or "").lower() for a in acts))

    def test_route_non_renewal(self):
        self._decide()
        self.assertTrue(self.review.non_renewal_approved)

    def test_route_recruitment_plan_new_line(self):
        self._decide()
        line = self.recruit.plan_line_id
        self.assertEqual((line.year, line.planned), (2028, 2))  # 1 titulaire + 1
        act = self.sheet.sudo().activity_ids.filtered(lambda a: "job request" in (a.summary or ""))
        self.assertEqual(act.user_id, self.manager_user)
        self.assertEqual(act.date_deadline, date(2027, 3, 9) + timedelta(days=30))

    def test_route_recruitment_plan_existing_line(self):
        plan = self.env["his.hr.headcount.plan"].sudo().create({"year": 2028, "job_id": self.job_g.id, "planned": 5})
        self.env.company.his_hr_request_window_start = date(2027, 10, 1)
        self._decide()
        self.assertEqual(plan.planned, 6)
        act = self.sheet.sudo().activity_ids.filtered(lambda a: "job request" in (a.summary or ""))
        self.assertEqual(act.date_deadline, date(2027, 10, 1))

    def test_route_department_training(self):
        self._decide()
        need = self.train.sudo().training_need_id
        self.assertEqual(
            (need.source, need.department_id, need.headcount, need.theme_id), ("gpec", self.dept_a, 4, self.theme)
        )

    def test_route_other_kinds_task_talent(self):
        self.env["his.hr.gpec.decision"].with_user(self.director_user).create(
            {"sheet_id": self.sheet.id, "kind": "reorganisation", "name": "Merge the two teams"}
        )
        self._decide()
        acts = self.sheet.sudo().activity_ids.filtered(lambda a: "Merge the two teams" in (a.summary or ""))
        self.assertEqual(acts.user_id, self.talent_user)

    def test_manager_message_neutral(self):
        self._decide()
        msg = self.sheet.sudo().message_ids.filtered(lambda m: self.manager_user.partner_id in m.partner_ids)
        self.assertTrue(msg)
        for cat in self.env["his.hr.gpec.category"].search([]):
            self.assertNotIn(cat.name, msg.body)

    def test_decide_idempotent(self):
        self._decide()
        self.sheet.sudo()._his_route()
        self.assertEqual(self.env["his.hr.development.action"].sudo().search_count([("origin", "=", "gpec")]), 3)
        self.assertEqual(self.recruit.plan_line_id.planned, 2)
        self.assertEqual(
            len(self.sheet.sudo().activity_ids.filtered(lambda a: "incentive" in (a.summary or "").lower())), 1
        )
