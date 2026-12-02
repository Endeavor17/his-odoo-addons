from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisQvpCase


@tagged("post_install", "-at_install")
class TestTeam(HisQvpCase):
    def _result(self, campaign, department):
        return self.env["his.hr.qvp.team.result"].search(
            [("campaign_id", "=", campaign.id), ("department_id", "=", department.id)]
        )

    def test_team_result_enough(self):
        team = self._staff(6, self.dept_b)
        campaign = self._campaign(team)
        for emp in team[:5]:
            self._reply(self._answer_of(campaign, emp), value=4)
        campaign._his_close()
        result = self._result(campaign, self.dept_b)
        self.assertEqual((result.invited, result.respondents, result.enough), (6, 5, True))
        self.assertEqual((result.score, result.colour, result.response_rate), (80, "green", 83.3))
        self.assertEqual(len(result.line_ids), 9)
        self.assertEqual(set(result.line_ids.mapped("average")), {4.0})

    def test_under_minimum_shows_nothing(self):
        team = self._staff(10, self.dept_b)
        campaign = self._campaign(team)
        for emp in team[:4]:
            self._reply(self._answer_of(campaign, emp), value=1)
        campaign._his_close()
        self.env.invalidate_all()
        result = self._result(campaign, self.dept_b).with_user(self.director_user)
        self.assertEqual((result.respondents, result.enough), (4, False))
        self.assertFalse(result.score or result.colour or result.line_ids)
        self.assertFalse(result.sudo().activity_ids | self.dept_b.activity_ids, "no training task under the minimum")

    def test_red_team_tasks_training(self):
        team = self._staff(5, self.dept_b)
        campaign = self._campaign(team)
        for emp in team:
            self._reply(self._answer_of(campaign, emp), value=2)
        campaign._his_close()
        self.assertEqual(self._result(campaign, self.dept_b).colour, "red")
        task = self._result(campaign, self.dept_b).activity_ids.filtered(lambda a: a.user_id == self.training_user)
        self.assertIn("Rachid Accueil", task.summary)

    def test_close_idempotent(self):
        team = self._staff(5, self.dept_b)
        campaign = self._campaign(team)
        for emp in team:
            self._reply(self._answer_of(campaign, emp), value=2)
        campaign._his_close()
        campaign.sudo().state = "open"
        campaign._his_close()
        self.assertEqual(len(self._result(campaign, self.dept_b)), 1)
        self.assertEqual(len(self._result(campaign, self.dept_b).activity_ids), 1)

    def test_director_reads_results_not_answers(self):
        team = self._staff(5, self.dept_b)
        campaign = self._campaign(team)
        for emp in team:
            self._reply(self._answer_of(campaign, emp), value=3)
        campaign._his_close()
        result = self._result(campaign, self.dept_b)
        self.env.invalidate_all()
        self.assertEqual(result.with_user(self.director_user).read(["score"])[0]["score"], 60)
        with self.assertRaises(AccessError):
            self.env["his.hr.qvp.answer"].with_user(self.director_user).search([])
        for user in (self.manager_user, self.receiving_user):
            with self.assertRaises(AccessError):
                self.env["his.hr.qvp.team.result"].with_user(user).search([])
