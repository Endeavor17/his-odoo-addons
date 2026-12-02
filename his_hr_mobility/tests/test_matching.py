from datetime import date

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisMobilityCase


@tagged("post_install", "-at_install")
class TestMatching(HisMobilityCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.target_job.write({"his_staff": True, "no_of_recruitment": 1})

    def _suggestions(self, job=None):
        return self.env["his.hr.mobility.suggestion"].search([("job_id", "=", (job or self.target_job).id)])

    def test_score_formula(self):
        self._give_skills(self.employee, a=80, b=30)
        self.assertEqual(self.target_job._his_matching_score(self.employee), 79)

    def test_threshold_filters(self):
        self._give_skills(self.employee, a=80, b=30)
        self._give_skills(self.teacher, a=30, b=30)
        self.assertEqual(self.target_job._his_refresh_suggestions(), 1)
        sugg = self._suggestions()
        self.assertEqual((sugg.employee_id, sugg.score), (self.employee, 79))
        self.assertEqual(sugg.matching_skill_ids, self.skill_a | self.skill_b)
        self.assertEqual(sugg.seniority_months, 14)

    def test_no_self_suggestion(self):
        self._give_skills(self.employee)
        self._give_skills(self.manager_emp)
        self.manager_emp.job_id = self.target_job
        self._request(kind="job_change", target_job_id=self.target_job.id)
        self.assertEqual(self.target_job._his_refresh_suggestions(), 0)
        self.assertFalse(self._suggestions())

    def test_job_request_approval_refreshes_and_tasks_talent(self):
        self._give_skills(self.employee)
        job_request = self.env["his.hr.job.request"].create(
            {"job_title": self.target_job.name, "job_id": self.target_job.id, "reason": "replacement"}
        )
        job_request._his_approve()
        self.assertEqual(self._suggestions().employee_id, self.employee)
        self.assertEqual(len(self._acts(self.target_job, self.talent_user)), 1)

    def test_refresh_idempotent(self):
        self._give_skills(self.employee)
        self.assertEqual(self.target_job._his_refresh_suggestions(), 1)
        self.env["hr.job"]._his_cron_suggestions()
        self.assertEqual(len(self._suggestions()), 1)
        self.assertEqual(len(self._acts(self.target_job, self.talent_user)), 1)
        # Une suggestion ecartee le reste.
        self._suggestions().with_user(self.talent_user).action_dismiss()
        self.target_job._his_refresh_suggestions()
        self.assertEqual(self._suggestions().state, "dismissed")

    def test_propose_asks_employee_then_study(self):
        self._give_skills(self.employee)
        self.target_job._his_refresh_suggestions()
        sugg = self._suggestions()
        with self.assertRaises(AccessError):
            sugg.with_user(self.manager_user).action_propose()
        sugg.with_user(self.talent_user).action_propose()
        req = sugg.request_id
        self.assertEqual((req.state, req.origin, sugg.state), ("interest", "suggestion", "proposed"))
        self.assertTrue(self._acts(req, self.employee_user))
        # Le responsable n'en sait rien tant que le salarie n'a pas accepte.
        self.assertFalse(self.env["his.hr.mobility.request"].with_user(self.manager_user).search([]))
        req.with_user(self.employee_user).action_accept_interest()
        self.assertEqual(req.state, "study")
        self.assertEqual(req.current_job_id, self.staff_job)
        self.assertTrue(self._acts(req, self.talent_user))

    def test_interest_declined_dismisses(self):
        self._give_skills(self.employee)
        self.target_job._his_refresh_suggestions()
        sugg = self._suggestions()
        sugg.with_user(self.talent_user).action_propose()
        sugg.request_id.with_user(self.employee_user).action_decline_interest()
        self.assertEqual((sugg.request_id.state, sugg.state), ("cancelled", "dismissed"))

    def test_interest_deadline_cancels(self):
        self._give_skills(self.employee)
        self.target_job._his_refresh_suggestions()
        sugg = self._suggestions()
        sugg.with_user(self.talent_user).action_propose()
        req = sugg.request_id
        self.assertEqual(req.due_date, date(2027, 3, 14))
        self._cron(date(2027, 3, 14))
        self.assertEqual(req.state, "interest")
        self._cron(date(2027, 3, 15))
        self.assertEqual((req.state, sugg.state), ("cancelled", "dismissed"))

    def test_job_without_skills_flags_notice(self):
        job = self.env["hr.job"].create({"name": "No skills (mobility test)", "his_staff": True})
        self.assertTrue(job.his_no_skills_notice)
        self.assertFalse(self.target_job.his_no_skills_notice)
        self._give_skills(self.employee)
        self.assertEqual(job._his_refresh_suggestions(), 0)

    def test_suggestions_hidden_from_manager_and_employee(self):
        self._give_skills(self.employee)
        self.target_job._his_refresh_suggestions()
        sugg = self._suggestions()
        for user in (self.manager_user, self.employee_user, self.director_user):
            with self.assertRaises(AccessError):
                sugg.with_user(user).read(["score"])
            with self.assertRaises(AccessError):
                self.target_job.with_user(user).read(["his_suggestion_ids"])
        self.assertEqual(sugg.with_user(self.head_user).score, 79)
