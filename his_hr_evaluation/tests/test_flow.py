from datetime import date

from dateutil.relativedelta import relativedelta

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import DEADLINES, HisEvaluationCase


@tagged("post_install", "-at_install")
class TestEvaluationFlow(HisEvaluationCase):
    def _start(self, employee=None):
        employee = employee or self.employee
        campaign = self.Campaign.sudo().search([("year", "=", 2027)]) or self._campaign()
        ev = self.Evaluation.sudo().search([("campaign_id", "=", campaign.id), ("employee_id", "=", employee.id)])
        if not ev:
            ev = self.Evaluation.sudo().create({"campaign_id": campaign.id, "employee_id": employee.id})
        campaign.state = "running"
        ev._his_start()
        return ev

    def _self_done(self, ev, user=None):
        user = user or self.employee_user
        mine = self._as(ev, user)
        for line in mine.line_ids:
            line.self_rating = "3"
        for obj in mine.objective_ids:
            obj.self_rating = "3"
        mine.action_submit_self()
        return ev

    def _manager_done(self, ev, recs=()):
        evaluator = ev.sudo().evaluator_id
        mgr = self._as(ev, evaluator)
        for line in mgr.line_ids:
            line.manager_rating = "3"
        for obj in mgr.objective_ids:
            obj.manager_rating = "3"
        mgr.write({"overall_rating": "3", "interview_date": date(2027, 3, 25)})
        Rec = self.env["his.hr.evaluation.recommendation"].with_user(evaluator)
        for kind, name in recs:
            vals = {"evaluation_id": ev.id, "kind": kind, "name": name}
            if kind == "training":
                vals["theme_id"] = self.theme.id
            Rec.create(vals)
        mgr.action_submit_manager()
        return ev

    def _hr_done(self, ev, status="kept"):
        talent = self._as(ev, self.talent_user)
        for rec in talent.recommendation_ids:
            rec.hr_status = status
        talent.review_id.opinion = "Fair evaluation."
        talent.action_send_validation()
        return ev

    def _acts(self, ev, user):
        return ev.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def test_submit_self_requires_ratings(self):
        ev = self._start()
        with self.assertRaises(UserError):
            self._as(ev, self.employee_user).action_submit_self()

    def test_submit_closes_employee_activity(self):
        ev = self._self_done(self._start())
        self.assertEqual(ev.state, "manager")
        self.assertFalse(self._acts(ev, self.employee_user))
        act = self._acts(ev, self.manager_user)
        self.assertEqual(len(act), 1)
        self.assertEqual(act.date_deadline, DEADLINES[1])

    def test_cron_self_deadline(self):
        ev = self._start()
        self.Evaluation._cron_his_evaluation(today=date(2027, 3, 20))
        self.assertEqual(ev.state, "self")
        self.Evaluation._cron_his_evaluation(today=date(2027, 3, 21))
        self.assertEqual(ev.state, "manager")
        self.assertTrue(ev.self_skipped)
        self.assertFalse(self._acts(ev, self.employee_user))

    def test_submit_manager_requires(self):
        ev = self._self_done(self._start())
        mgr = self._as(ev, self.manager_user)
        with self.assertRaises(UserError):
            mgr.action_submit_manager()
        for line in mgr.line_ids:
            line.manager_rating = "3"
        for obj in mgr.objective_ids:
            obj.manager_rating = "3"
        mgr.overall_rating = "3"
        with self.assertRaises(UserError):
            mgr.action_submit_manager()
        mgr.interview_date = date(2027, 3, 25)
        mgr.action_submit_manager()
        self.assertEqual(ev.state, "hr")
        self.assertFalse(self._acts(ev, self.manager_user))
        self.assertEqual(self._acts(ev, self.talent_user).date_deadline, DEADLINES[2])

    def test_only_evaluator_submits(self):
        ev = self._self_done(self._start())
        with self.assertRaises(AccessError):
            self._as(ev, self.talent_user).action_submit_manager()

    def test_opinion_user_fallback(self):
        talent_emp = self.env["hr.employee"].create(
            {"name": "Tarik Talent", "user_id": self.talent_user.id, "parent_id": self.manager_emp.id}
        )
        ev = self._manager_done(self._self_done(self._start(talent_emp), self.talent_user))
        self.assertFalse(self._acts(ev, self.talent_user))
        self.assertTrue(self._acts(ev, self.head_user))
        with self.assertRaises(AccessError):
            self._as(ev, self.talent_user).action_send_validation()

    def test_send_validation_requires_status(self):
        ev = self._manager_done(self._self_done(self._start()), recs=[("coaching", "Public speaking")])
        with self.assertRaises(UserError):
            self._as(ev, self.talent_user).action_send_validation()
        self._hr_done(ev)
        self.assertEqual(ev.state, "validation")
        self.assertTrue(self._acts(ev, self.head_user))

    def test_return_to_manager(self):
        ev = self._manager_done(self._self_done(self._start()))
        wizard = self.env["his.hr.evaluation.return"].with_user(self.talent_user).create(
            {"evaluation_id": ev.id, "reason": "Ratings do not match the comments"}
        )
        wizard.action_confirm()
        self.assertEqual(ev.state, "manager")
        self.assertIn("Ratings do not match the comments", ev.private_id.return_reasons)
        self.assertFalse(
            ev.sudo().message_ids.filtered(lambda m: "Ratings do not match" in (m.body or "")),
            "the reason never goes to the chatter",
        )
        self.assertTrue(self._acts(ev, self.manager_user))
        self.assertFalse(self._acts(ev, self.talent_user))
        with self.assertRaises(AccessError):
            self.env["his.hr.evaluation.return"].with_user(self.manager_user).create(
                {"evaluation_id": ev.id, "reason": "x"}
            ).action_confirm()

    def test_validate_routes(self):
        ev = self._manager_done(
            self._self_done(self._start()),
            recs=[
                ("training", "Advanced Excel"),
                ("coaching", "Public speaking"),
                ("mobility", "Open to a coordinator post"),
                ("other", "Dropped idea"),
            ],
        )
        self._as(ev, self.talent_user).recommendation_ids.filtered(lambda r: r.kind != "other").write(
            {"hr_status": "kept"}
        )
        self._as(ev, self.talent_user).recommendation_ids.filtered(lambda r: r.kind == "other").hr_status = "dropped"
        self._as(ev, self.talent_user).action_send_validation()
        self._as(ev, self.head_user).action_validate()
        self.assertEqual(ev.state, "shared")
        self.assertEqual(ev.validated_by_id, self.head_user)
        recs = {r.kind: r for r in ev.recommendation_ids}
        self.assertFalse(recs["other"].action_id)
        owners = {k: recs[k].action_id.owner_id for k in ("training", "coaching", "mobility")}
        self.assertEqual(owners, {"training": self.training_user, "coaching": self.manager_user, "mobility": self.talent_user})
        for kind in ("training", "coaching", "mobility"):
            action = recs[kind].action_id
            self.assertEqual(action.origin, "evaluation")
            self.assertEqual(action.employee_id, self.employee)
            self.assertEqual(action.due_date, date(2027, 3, 9) + relativedelta(months=3))
        self.assertTrue(recs["training"].action_id.need_id)
        self.assertTrue(self._acts(ev, self.employee_user))
        self.assertFalse(self._acts(ev, self.head_user))

    def test_batch_validate_refuses_own(self):
        head_emp = self.env["hr.employee"].search([("user_id", "=", self.head_user.id)])
        own = self._hr_done(self._manager_done(self._self_done(self._start(head_emp), self.head_user)))
        other = self._hr_done(self._manager_done(self._self_done(self._start())))
        with self.assertRaises(AccessError):
            (other | own).with_user(self.head_user).action_validate()
        self.assertEqual((other | own).mapped("state"), ["validation", "validation"])

    def test_director_validates_head(self):
        head_emp = self.env["hr.employee"].search([("user_id", "=", self.head_user.id)])
        ev = self._start(head_emp)
        self.assertEqual(ev.evaluator_id, self.director_user)
        self._hr_done(self._manager_done(self._self_done(ev, self.head_user)))
        self.assertTrue(self._acts(ev, self.director_user))
        self._as(ev, self.director_user).action_validate()
        self.assertEqual(ev.state, "shared")

    def test_cron_late_manager(self):
        ev = self._self_done(self._start())
        self.Evaluation._cron_his_evaluation(today=date(2027, 3, 31))
        self.assertFalse(self._acts(ev, self.head_user))
        self.Evaluation._cron_his_evaluation(today=date(2027, 4, 1))
        self.Evaluation._cron_his_evaluation(today=date(2027, 4, 2))
        self.assertEqual(len(self._acts(ev, self.head_user)), 1)

    def test_change_evaluator_moves_task(self):
        ev = self._self_done(self._start())
        self._as(ev, self.talent_user).evaluator_id = self.receiving_user
        self.assertFalse(self._acts(ev, self.manager_user))
        self.assertTrue(self._acts(ev, self.receiving_user))
        with self.assertRaises(AccessError):
            self._as(ev, self.manager_user).read(["state"])

    def test_cancel_keeps_person_off_the_list(self):
        campaign = self._campaign()
        campaign.with_user(self.talent_user).action_prepare()
        ev = campaign.sudo().evaluation_ids.filtered(lambda e: e.employee_id == self.other_emp)
        ev.with_user(self.talent_user).action_cancel()
        self.assertEqual(ev.state, "cancelled")
        campaign.with_user(self.talent_user).action_prepare()
        self.assertEqual(len(campaign.sudo().evaluation_ids.filtered(lambda e: e.employee_id == self.other_emp)), 1)
        campaign.with_user(self.talent_user).action_launch()
        self.assertEqual(ev.state, "cancelled")

    def test_cancel_not_after_shared(self):
        ev = self._hr_done(self._manager_done(self._self_done(self._start())))
        self._as(ev, self.head_user).action_validate()
        with self.assertRaises(UserError):
            self._as(ev, self.talent_user).action_cancel()
