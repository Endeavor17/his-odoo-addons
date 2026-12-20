from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import HisGpecCase


@tagged("post_install", "-at_install")
class TestReview(HisGpecCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cat = {x: cls.env.ref(f"his_hr_gpec.category_{x}") for x in ("star", "high_potential", "solid", "at_risk")}

    def _sara(self, rating="3", **kw):
        self._ev(self.employee, rating=rating, **kw)
        gpec = self._prepared()
        return self._as(self._review(gpec, self.employee), self.talent_user)

    def test_grid_proposal(self):
        review = self._sara()
        review.potential = "high"
        self.assertEqual((review.proposed_category_id, review.category_id), (self.cat["high_potential"],) * 2)
        review.sudo().performance = "4"
        self.assertEqual(review.category_id, self.cat["star"])

    def test_override_needs_comment(self):
        review = self._sara()
        review.potential = "high"
        with self.assertRaises(ValidationError), self.cr.savepoint():
            review.category_id = self.cat["at_risk"]
        review.write({"category_id": self.cat["at_risk"].id, "category_comment": "Calibrated down"})
        self.assertEqual(review.category_id, self.cat["at_risk"])

    def test_gaps(self):
        self._give_skills(self.employee, a=60, b=30)
        review = self._sara()
        self.assertEqual((review.gap_state, review.gap_skill_ids), ("gap", self.skill_a))
        self.employee.employee_skill_ids.filtered(lambda s: s.skill_id == self.skill_a).skill_level_id = self.levels[80]
        review.action_refresh_gaps()
        self.assertEqual(review.gap_state, "ok")

    def test_gaps_unknown_without_job_skills(self):
        self.employee.job_id = self.env["hr.job"].create({"name": "No skills (gpec test)"})
        self.assertEqual(self._sara().gap_state, "unknown")

    def test_send_test(self):
        review = self._sara()
        with self.assertRaises(UserError):
            review.action_send_test()
        survey = self.env["survey.survey"].create(
            {"title": "English level (gpec)", "scoring_type": "scoring_with_answers"}
        )
        review.survey_id = survey
        review.action_send_test()
        answer = review.test_answer_id
        self.assertEqual(answer.partner_id, self.employee_user.partner_id)
        answer.sudo().write({"state": "done", "scoring_percentage": 75.0})
        self.assertEqual(review.test_score, 75.0)

    def test_non_renewal_needs_end_date(self):
        review = self._sara()
        with self.assertRaises(ValidationError):
            self.env["his.hr.gpec.action"].with_user(self.talent_user).create(
                {"review_id": review.id, "kind": "non_renewal", "name": "End"}
            )

    def test_training_needs_theme(self):
        review = self._sara()
        Action = self.env["his.hr.gpec.action"].with_user(self.talent_user)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            Action.create({"review_id": review.id, "kind": "training", "name": "Excel"})
        Action.create({"review_id": review.id, "kind": "training", "name": "Excel", "theme_id": self.theme.id})

    def test_open_actions_shown(self):
        action = (
            self.env["his.hr.development.action"]
            .sudo()
            .create(
                {
                    "employee_id": self.employee.id,
                    "kind": "coaching",
                    "name": "Coach (open)",
                    "owner_id": self.manager_user.id,
                }
            )
        )
        self.assertIn(action, self._sara().open_action_ids)

    def test_previous_category(self):
        eval26 = self._campaign(year=2026)
        g26 = self._gpec(year=2026, evaluation_campaign_id=eval26.id)
        sheet26 = g26._his_sheet_for("department", self.dept_a.id)
        self.env["his.hr.gpec.review"].sudo().create(
            {
                "campaign_id": g26.id,
                "sheet_id": sheet26.id,
                "employee_id": self.employee.id,
                "category_id": self.cat["solid"].id,
            }
        )
        self.assertEqual(self._sara().previous_category_id, self.cat["solid"])

    def test_write_guards(self):
        review = self._sara()
        review.potential = "medium"
        sheet = review.sudo().sheet_id
        sheet.state = "calibration"
        review.potential = "low"
        with self.assertRaises(AccessError):
            review.write({"performance": "4"})
        with self.assertRaises(AccessError):
            self._as(review, self.director_user).write({"potential": "high"})
        line = (
            self.env["his.hr.gpec.action"]
            .with_user(self.talent_user)
            .create({"review_id": review.id, "kind": "coaching", "name": "Coach"})
        )
        with self.assertRaises(AccessError):
            line.write({"decision": "approved"})
        sheet.state = "validation"
        with self.assertRaises(AccessError):
            self._as(review, self.talent_user).write({"potential": "high"})
        sheet.state = "decision"
        self._as(line, self.director_user).write({"decision": "approved"})
        with self.assertRaises(AccessError):
            self._as(line, self.talent_user).write({"decision": "rejected"})
        with self.assertRaises(AccessError):
            self._as(line, self.director_user).write({"name": "Something else"})

    def test_director_fills_director_run_sheet(self):
        head_emp = self._emp_of(self.head_user)
        self._ev(head_emp)
        review = self._review(self._prepared(), head_emp)
        self._as(review, self.director_user).potential = "high"
        self.assertEqual(review.potential, "high")
        with self.assertRaises(AccessError):
            self._as(review, self.head_user).write({"potential": "low"})
