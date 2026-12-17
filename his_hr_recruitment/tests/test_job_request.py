from datetime import timedelta

from odoo.exceptions import AccessError, UserError

from .common import HisRecruitmentCase


class TestJobRequest(HisRecruitmentCase):
    def test_window_closed_refuses_planned_request(self):
        self.env.company.write({"his_hr_request_window_start": False, "his_hr_request_window_end": False})
        with self.assertRaises(UserError):
            self._request().action_submit()
        req = self._request(reason="replacement")
        req.action_submit()
        self.assertEqual(req.state, "submitted")

    def test_in_plan_is_approved_by_head(self):
        req = self._request()
        req.action_submit()
        self.assertTrue(req.sudo().activity_ids.filtered(lambda a: a.user_id == self.talent_user))
        before = self.staff_job.no_of_recruitment
        req.with_user(self.head_user).action_check_plan()
        self.assertEqual(req.state, "approved")
        job = req.job_id
        self.assertTrue(job.his_staff)
        self.assertEqual(job.his_requester_id, self.manager_user)
        self.assertIn(self.manager_user, job.interviewer_ids)
        self.assertEqual(job.no_of_recruitment, before + 1)

    def test_new_job_recruiter_is_talent_holder(self):
        # recette : le poste cree en sudo avait OdooBot pour recruteur
        req = self._request(job_id=False, job_title="Archivist")
        req.action_submit()
        req.with_user(self.head_user).action_check_plan()
        req.with_user(self.director_user).write({"decision": "recruit", "decision_note": "<p>Go</p>"})
        req.with_user(self.director_user).action_decide()
        self.assertEqual(req.job_id.user_id, self.talent_user)

    def test_new_job_title_creates_job_and_goes_to_director(self):
        req = self._request(job_id=False, job_title="Archivist")
        req.action_submit()
        self.assertFalse(req.in_plan)
        req.with_user(self.head_user).action_check_plan()
        self.assertEqual(req.state, "director")
        self.assertEqual(req.director_due, self.today + timedelta(days=30))
        req.with_user(self.director_user).write({"decision": "recruit", "decision_note": "<p>Go</p>"})
        req.with_user(self.director_user).action_decide()
        self.assertEqual(req.state, "approved")
        self.assertEqual(req.job_id.name, "Archivist")
        self.assertTrue(req.job_id.his_staff)

    def test_plan_full_goes_to_director(self):
        self.env["his.hr.headcount.plan"].search([("job_id", "=", self.staff_job.id)]).planned = 1
        self.employee.sudo().job_id = self.staff_job
        req = self._request()
        req.action_submit()
        self.assertFalse(req.in_plan)
        req.with_user(self.head_user).action_check_plan()
        self.assertEqual(req.state, "director")

    def test_no_plan_line_goes_to_director(self):
        self.env["his.hr.headcount.plan"].search([("job_id", "=", self.staff_job.id)]).unlink()
        req = self._request()
        req.action_submit()
        req.with_user(self.head_user).action_check_plan()
        self.assertEqual(req.state, "director")

    def _at_director(self):
        req = self._request(reason="outside", job_id=False, job_title="Data Analyst")
        req.action_submit()
        req.with_user(self.head_user).action_check_plan()
        return req

    def test_director_refusal_notifies_requester(self):
        req = self._at_director()
        req.with_user(self.director_user).write({"decision": "refuse", "decision_note": "<p>No budget this year</p>"})
        req.with_user(self.director_user).action_decide()
        self.assertEqual(req.state, "refused")
        mails = self._mails_to(self.manager_user.email)
        self.assertTrue(mails.filtered(lambda m: "No budget this year" in (m.body_html or "")))

    def test_decision_needs_written_note(self):
        req = self._at_director()
        req.with_user(self.director_user).write({"decision": "refuse"})
        with self.assertRaises(UserError):
            req.with_user(self.director_user).action_decide()

    def test_director_other_solution_closes(self):
        req = self._at_director()
        req.with_user(self.director_user).write({"decision": "training", "decision_note": "<p>Train Karim</p>"})
        req.with_user(self.director_user).action_decide()
        self.assertEqual(req.state, "other")
        self.assertFalse(req.job_id)

    def test_only_director_decides(self):
        req = self._at_director()
        req.sudo().write({"decision": "recruit", "decision_note": "<p>x</p>"})
        with self.assertRaises(AccessError):
            req.with_user(self.head_user).action_decide()

    def test_opinions_hidden_between_authors(self):
        req = self._request()
        req.action_submit()
        Opinion = self.env["his.hr.job.request.opinion"]
        mine = Opinion.with_user(self.talent_user).create({"request_id": req.id, "body": "<p>Strong need</p>"})
        head = Opinion.with_user(self.head_user).create({"request_id": req.id, "body": "<p>Can wait</p>"})
        self.assertEqual(mine.role, "talent")
        self.assertEqual(head.role, "head")
        self.assertEqual(Opinion.with_user(self.head_user).search([("request_id", "=", req.id)]), head)
        self.assertEqual(Opinion.with_user(self.talent_user).search([("request_id", "=", req.id)]), mine)
        self.assertEqual(Opinion.with_user(self.director_user).search([("request_id", "=", req.id)]), mine | head)
        with self.assertRaises(AccessError):
            Opinion.with_user(self.manager_user).search([])

    def test_director_reminder_and_escalation_once(self):
        req = self._at_director()
        Req = self.env["his.hr.job.request"]
        director_acts = lambda: req.sudo().activity_ids.filtered(lambda a: a.user_id == self.director_user)  # noqa: E731
        head_acts = lambda: req.sudo().activity_ids.filtered(lambda a: a.user_id == self.head_user)  # noqa: E731
        self.assertEqual(len(director_acts()), 1)
        Req._cron_director_deadlines(today=self.today + timedelta(days=22))
        self.assertEqual(len(director_acts()), 1)
        Req._cron_director_deadlines(today=self.today + timedelta(days=23))
        Req._cron_director_deadlines(today=self.today + timedelta(days=24))
        self.assertEqual(len(director_acts()), 2)
        heads = len(head_acts())
        Req._cron_director_deadlines(today=self.today + timedelta(days=30))
        Req._cron_director_deadlines(today=self.today + timedelta(days=31))
        self.assertEqual(len(head_acts()), heads + 1)

    def test_publish_needs_pool_check(self):
        job = self._approved_job()
        job.sudo().write({"his_pool_checked": False, "his_published": False})
        with self.assertRaises(UserError):
            job.with_user(self.talent_user).action_his_publish()
        job.with_user(self.talent_user).his_pool_checked = True
        job.with_user(self.talent_user).action_his_publish()
        self.assertTrue(job.his_published)
        self.assertIn(job, self.env["hr.job"].search(self.env["hr.job"]._his_open_domain()))
        job.with_user(self.talent_user).his_closing_date = self.today - timedelta(days=1)
        self.assertNotIn(job, self.env["hr.job"].search(self.env["hr.job"]._his_open_domain()))

    def test_manager_sees_only_own_requests(self):
        mine = self._request()
        other = self._request(user=self.head_user)
        visible = self.env["his.hr.job.request"].with_user(self.manager_user).search([])
        self.assertIn(mine, visible)
        self.assertNotIn(other, visible)

    def test_yearly_needs_counts_approved_headcount(self):
        req = self._request(headcount=2)
        req.action_submit()
        req.with_user(self.head_user).action_check_plan()
        groups = self.env["his.hr.job.request"]._read_group(
            [("state", "=", "approved"), ("year", "=", self.today.year)], ["job_id"], ["headcount:sum"]
        )
        # + la demande approuvee par setUp (poste publie de recette)
        self.assertEqual(groups, [(self.staff_job, 3)])

    def test_job_without_approved_request_is_not_published(self):
        Job = self.env["hr.job"].with_user(self.talent_user)
        job = Job.create({"name": "Side door", "his_staff": True, "his_pool_checked": True})
        with self.assertRaisesRegex(UserError, "approved job request"):
            job.action_his_publish()
        request = self._approved_job().his_request_id
        for vals in ({"his_request_id": request.id}, {"his_published": True}):
            with self.subTest(vals), self.assertRaises(AccessError):
                job.write(vals)
            with self.subTest(vals), self.assertRaises(AccessError):
                Job.create({"name": "Side door 2", "his_staff": True, **vals})

    def test_request_moves_through_its_buttons(self):
        req = self._request()
        req.action_submit()
        for vals in ({"state": "approved"}, {"hired_count": 3}, {"decided_by_id": self.talent_user.id}):
            with self.assertRaises(AccessError, msg=str(vals)), self.cr.savepoint():
                req.with_user(self.talent_user).write(vals)
        opinion = (
            self.env["his.hr.job.request.opinion"]
            .with_user(self.talent_user)
            .create({"request_id": req.id, "body": "<p>Avis</p>"})
        )
        with self.assertRaises(AccessError):
            opinion.with_user(self.talent_user).write({"author_id": self.head_user.id})
