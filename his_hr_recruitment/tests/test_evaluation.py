from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError

from .common import HisRecruitmentCase


class TestEvaluation(HisRecruitmentCase):
    def _acts(self, app, user):
        return app.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def test_booking_opens_two_evaluations(self):
        app, _slot = self._booked()
        app = app.sudo()
        default = self.env.ref("his_hr_recruitment.survey_staff_interview")
        self.assertEqual(app.his_talent_input_id.survey_id, default)
        self.assertEqual(app.his_talent_input_id.partner_id, self.talent_user.partner_id)
        self.assertEqual(app.his_manager_input_id.partner_id, self.manager_user.partner_id)
        self.assertEqual((app.his_talent_input_id | app.his_manager_input_id).applicant_id, app)
        self.assertEqual(len(self._acts(app, self.talent_user)), 1)
        self.assertEqual(len(self._acts(app, self.manager_user)), 1)

    def test_verdict_needs_own_survey_done(self):
        app, _slot = self._booked()
        with self.assertRaises(UserError):
            app.with_user(self.talent_user).action_his_verdict("approve")
        self._finish(app.sudo().his_talent_input_id)
        app.with_user(self.talent_user).action_his_verdict("approve")
        self.assertEqual(app.his_talent_verdict, "approve")
        self.assertFalse(self._acts(app, self.talent_user))

    def test_stranger_cannot_give_verdict(self):
        app, _slot = self._booked()
        with self.assertRaises(AccessError):
            app.with_user(self.head_user).action_his_verdict("approve")

    def test_two_approvals_move_to_salary(self):
        app = self._evaluated()
        self.assertEqual(app.his_state, "salary")
        self.assertEqual(len(self._acts(app, self.manager_user)), 1)

    def test_one_refusal_refuses_and_notifies(self):
        app, _slot = self._booked()
        self._finish(app.sudo().his_manager_input_id)
        app.with_user(self.manager_user).action_his_verdict("refuse")
        self.assertEqual(app.his_state, "refused")
        self.assertEqual(app.refuse_reason_id, self.env.ref("his_hr_recruitment.refuse_reason_not_fit"))
        self.assertFalse(app.active)

    def test_daily_reminder_only_to_late_evaluator(self):
        start = fields.Datetime.now().replace(microsecond=0) + timedelta(hours=2)
        app, _slot = self._booked(start=start)
        self._finish(app.sudo().his_talent_input_id)
        Applicant = self.env["hr.applicant"]
        reminders = lambda: self.env["mail.mail"].search(  # noqa: E731
            [("model", "=", "hr.applicant"), ("res_id", "=", app.id), ("subject", "ilike", "evaluation")]
        )
        # Day after tomorrow: an interview at now + 2 h can fall on tomorrow's local date after 22:00.
        tomorrow = fields.Date.today() + timedelta(days=2)
        Applicant._cron_evaluation_reminders(today=tomorrow)
        self.assertEqual(app.his_state, "evaluation")
        self.assertEqual(len(reminders()), 1)
        self.assertIn(self.manager_user.email, reminders().email_to)
        self.assertNotIn(self.talent_user.email, reminders().email_to)
        Applicant._cron_evaluation_reminders(today=tomorrow)
        self.assertEqual(len(reminders()), 1)
        Applicant._cron_evaluation_reminders(today=tomorrow + timedelta(days=1))
        self.assertEqual(len(reminders()), 2)

    def test_no_reminder_before_interview(self):
        app, _slot = self._booked()
        self.env["hr.applicant"]._cron_evaluation_reminders(today=fields.Date.today())
        self.assertEqual(app.his_state, "interview")

    def test_job_survey_wins_over_default(self):
        survey = self.env["survey.survey"].create({"title": "Job-specific grid", "access_mode": "token"})
        self.job_open.sudo().survey_id = survey
        app, _slot = self._booked()
        self.assertEqual(app.sudo().his_talent_input_id.survey_id, survey)
