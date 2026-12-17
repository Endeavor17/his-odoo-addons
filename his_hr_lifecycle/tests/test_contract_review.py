from datetime import timedelta

from odoo import fields
from odoo.addons.his_hr_dossier.tests.common import HisHrCase
from odoo.exceptions import AccessError, UserError


class TestContractReview(HisHrCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.today()
        cls.Deadline = cls.env["his.hr.deadline"]
        cls.Review = cls.env["his.hr.contract.review"]

    def _end_in(self, employee, days):
        employee.version_id.sudo().contract_date_end = self.today + timedelta(days=days)
        return self.Deadline.search(
            [("employee_id", "=", employee.id), ("kind", "=", "contract_end"), ("state", "=", "open")]
        )

    def _review_for(self, employee, days=20):
        deadline = self._end_in(employee, days)
        self.Deadline._cron_process(self.today)
        return self.Review.search([("deadline_id", "=", deadline.id)]), deadline

    def _decide(self, review, decision, **vals):
        review.write(dict(vals, decision=decision))
        review.with_user(self.head_user).action_decide()

    def test_alert_creates_review_and_survey_invitation(self):
        review, _dl = self._review_for(self.employee)
        self.assertEqual(len(review), 1)
        self.assertEqual(review.state, "sent")
        self.assertEqual(review.kind, "contract_end")
        self.assertEqual(review.manager_user_id, self.manager_user)
        self.assertEqual(review.survey_input_id.partner_id, self.manager_user.partner_id)

    def test_no_second_review_on_rerun(self):
        _review, deadline = self._review_for(self.employee)
        deadline._his_on_alert()
        self.assertEqual(self.Review.search_count([("deadline_id", "=", deadline.id)]), 1)

    def test_reminder_goes_to_manager(self):
        _review, deadline = self._review_for(self.employee, days=10)
        self.Deadline._cron_process(self.today)
        self.assertEqual(deadline.state, "reminded")
        activities = self.env["mail.activity"].search(
            [
                ("res_model", "=", "his.hr.deadline"),
                ("res_id", "=", deadline.id),
                ("user_id", "=", self.manager_user.id),
            ]
        )
        self.assertEqual(len(activities), 1)

    def test_employee_without_manager_goes_to_head(self):
        self.employee.parent_id = False
        review, _dl = self._review_for(self.employee)
        self.assertEqual(review.manager_user_id, self.head_user)

    def test_manager_recommendation_stops_reminders(self):
        review, deadline = self._review_for(self.employee, days=10)
        as_manager = review.with_user(self.manager_user)
        as_manager.write({"recommendation": "renew", "manager_comment": "Reliable"})
        as_manager.action_submit_recommendation()
        self.assertEqual(review.state, "evaluated")
        self.assertEqual(deadline.state, "done")
        before = self.env["mail.activity"].search_count([("res_model", "=", "his.hr.deadline")])
        self.Deadline._cron_process(self.today)
        self.assertEqual(self.env["mail.activity"].search_count([("res_model", "=", "his.hr.deadline")]), before)

    def test_submit_closes_the_manager_tasks(self):
        review, deadline = self._review_for(self.employee, days=10)
        self.Deadline._cron_process(self.today)
        self.assertTrue(review.activity_ids and deadline.activity_ids)
        as_manager = review.with_user(self.manager_user)
        as_manager.write({"recommendation": "confirm"})
        as_manager.action_submit_recommendation()
        self.assertNotIn(self.manager_user, review.activity_ids.user_id)
        self.assertFalse(deadline.activity_ids)

    def test_ack_is_named_after_the_letter(self):
        review, _dl = self._review_for(self.employee)
        self._decide(review, "confirm")
        self.assertEqual(review.ack_id.name, self.env.ref("his_hr_lifecycle.report_contract_confirmation").name)

    def test_submit_hands_the_decision_to_the_head(self):
        review, _dl = self._review_for(self.employee)
        as_manager = review.with_user(self.manager_user)
        as_manager.write({"recommendation": "confirm"})
        as_manager.action_submit_recommendation()
        self.assertEqual(review.activity_ids.user_id, self.head_user)
        self._decide(review, "confirm")
        self.assertFalse(review.activity_ids)

    def test_no_resubmit_or_second_decision(self):
        review, _dl = self._review_for(self.employee)
        self._decide(review, "confirm")
        ack = review.ack_id
        review.with_user(self.head_user).action_decide()
        review.action_submit_recommendation()
        self.assertEqual(review.state, "notified")
        self.assertEqual(review.ack_id, ack)
        with self.assertRaises(AccessError):
            review.with_user(self.manager_user).write({"recommendation": "end"})

    def test_only_the_evaluating_manager_recommends(self):
        review, _dl = self._review_for(self.employee)
        other = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Other Manager",
                    "login": "other.manager@his.test",
                    "group_ids": [(6, 0, [self.env.ref("his_hr_dossier.group_hr_team_manager").id])],
                }
            )
        )
        self.manager_emp.parent_id = self.env["hr.employee"].create({"name": other.name, "user_id": other.id})
        with self.assertRaises(AccessError):
            review.with_user(other).write({"recommendation": "end"})

    def test_manager_does_not_see_own_review(self):
        self.manager_emp.parent_id = self.env["hr.employee"].create({"name": "Boss"})
        # fin de contrat sans debut : refusee par le coeur
        self.manager_emp.version_id.sudo().contract_date_start = "2026-01-01"
        review, _dl = self._review_for(self.manager_emp)
        self.assertTrue(review)
        self.assertFalse(self.Review.with_user(self.manager_user).search([("id", "=", review.id)]))

    def test_renew_probation_moves_trial_end(self):
        version = self.employee.version_id.sudo()
        version.trial_date_end = self.today + timedelta(days=20)
        self.Deadline._cron_process(self.today)
        review = self.Review.search([("employee_id", "=", self.employee.id), ("kind", "=", "trial_end")])
        new_end = self.today + timedelta(days=110)
        self._decide(review, "renew", new_end_date=new_end)
        self.assertEqual(version.trial_date_end, new_end)
        self.assertFalse(version.contract_date_end)
        self.assertTrue(
            self.Deadline.search(
                [("employee_id", "=", self.employee.id), ("kind", "=", "trial_end"), ("state", "=", "open")]
            )
        )

    def test_end_decision_stays_off_the_cv(self):
        review, _dl = self._review_for(self.employee)
        review.hr_evaluation = "<p>Weak</p>"
        self._decide(review, "end")
        review.ack_id._his_sign("Sara Salariee", "10.0.0.1")
        self.assertEqual(review.state, "done")
        self.assertFalse(self.env["hr.resume.line"].search([("employee_id", "=", self.employee.id)]))

    def test_cancelled_deadline_cancels_the_review(self):
        review, deadline = self._review_for(self.employee)
        self.employee.version_id.sudo().contract_date_end = False
        self.assertEqual(deadline.state, "cancelled")
        self.assertEqual(review.state, "cancelled")
        self.assertFalse(review.activity_ids)

    def test_manager_cannot_decide_fields(self):
        review, _dl = self._review_for(self.employee)
        with self.assertRaises(AccessError):
            review.with_user(self.manager_user).write({"decision": "confirm"})

    def test_manager_sees_only_own_team(self):
        outsider = self.env["hr.employee"].create({"name": "Omar Outsider", "contract_date_start": "2026-01-01"})
        review, _dl = self._review_for(outsider)
        self.assertFalse(self.Review.with_user(self.manager_user).search([("id", "=", review.id)]))

    def test_only_head_decides(self):
        review, _dl = self._review_for(self.employee)
        review.decision = "confirm"
        with self.assertRaises(AccessError):
            review.with_user(self.admin_user).action_decide()

    def test_renew_moves_contract_end_and_deadline(self):
        review, _dl = self._review_for(self.employee)
        new_end = self.today + timedelta(days=200)
        self._decide(review, "renew", new_end_date=new_end)
        self.assertEqual(review.state, "notified")
        self.assertEqual(self.employee.version_id.sudo().contract_date_end, new_end)
        open_dl = self.Deadline.search(
            [("employee_id", "=", self.employee.id), ("kind", "=", "contract_end"), ("state", "=", "open")]
        )
        self.assertEqual(open_dl.date, new_end)

    def test_renew_needs_later_date(self):
        review, _dl = self._review_for(self.employee)
        with self.assertRaises(UserError):
            self._decide(review, "renew", new_end_date=self.today)

    def test_ack_closes_review_and_adds_resume_line(self):
        review, _dl = self._review_for(self.employee)
        review.hr_evaluation = "<p>Meets expectations</p>"
        self._decide(review, "confirm")
        self.assertTrue(review.ack_id)
        review.ack_id._his_sign("Sara Salariee", "10.0.0.1")
        self.assertEqual(review.state, "done")
        line = self.env["hr.resume.line"].search([("employee_id", "=", self.employee.id)])
        self.assertTrue(line.filtered(lambda r: "Contract review" in r.name))
        self.assertNotIn("Meets expectations", line.description or "")

    def test_teacher_review(self):
        review, _dl = self._review_for(self.teacher)
        self._decide(review, "confirm")
        self.assertEqual(review.state, "notified")
        self.assertEqual(review.ack_id.employee_id, self.teacher)

    def test_review_moves_through_its_buttons(self):
        review, _dl = self._review_for(self.employee)
        hr_user = self.env["res.users"].create(
            {
                "name": "Officier RH",
                "login": "zz_review_hr",
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id, self.env.ref("hr.group_hr_user").id])],
            }
        )
        for vals in ({"state": "decided"}, {"decided_by_id": hr_user.id}):
            with self.assertRaises(AccessError, msg=str(vals)), self.cr.savepoint():
                review.with_user(hr_user).write(vals)
        review.with_user(hr_user).write({"decision": "confirm"})
        review.with_user(self.head_user).action_decide()
        self.assertEqual(review.state, "notified")
        with self.assertRaises(AccessError):
            review.with_user(hr_user).write({"decision": "end"})
