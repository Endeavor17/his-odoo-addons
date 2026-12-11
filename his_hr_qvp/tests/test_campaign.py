from datetime import date

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from .common import MARCH, HisQvpCase


@tagged("post_install", "-at_install")
class TestCampaign(HisQvpCase):
    def test_switch_off_sends_nothing(self):
        self.env.company.his_hr_qvp_enabled = False
        self.Campaign._cron_his_qvp(today=MARCH)
        self.assertFalse(self.Campaign.search([("company_id", "=", self.env.company.id)]))

    def test_open_invites_except_newcomers(self):
        newcomer, settled = self._staff(2, self.dept_a, prefix="New")
        newcomer.contract_date_start = date(2027, 2, 15)
        settled.contract_date_start = date(2027, 2, 1)
        self.Campaign._cron_his_qvp(today=MARCH)
        campaign = self.Campaign.search([("company_id", "=", self.env.company.id), ("month", "=", MARCH)])
        self.assertEqual((campaign.state, campaign.close_date), ("open", date(2027, 3, 31)))
        self.assertTrue(self._answer_of(campaign, self.employee))
        self.assertTrue(self._answer_of(campaign, settled), "a full month: invited")
        self.assertFalse(self._answer_of(campaign, newcomer), "first month: follow-ups cover them")
        self.assertFalse(self._answer_of(campaign, self.teacher), "no account, no invitation")
        msg = self.env["mail.message"].search(
            [
                ("model", "=", campaign._name),
                ("res_id", "=", campaign.id),
                ("partner_ids", "in", self.employee_user.partner_id.ids),
            ]
        )
        self.assertIn("/survey/start/", msg.body)
        self.Campaign._cron_his_qvp(today=MARCH)
        self.assertEqual(self.Campaign.search_count([("month", "=", MARCH)]), 1)

    def test_answer_scores_and_colour(self):
        trio = self._staff(3, self.dept_a)
        campaign = self._campaign(trio)
        answers = [self._answer_of(campaign, e) for e in trio]
        self._reply(answers[0], value=5, comment="All good.")
        self._reply(answers[1], value=3)
        self._reply(answers[2], value=1, intention=2)
        self.assertEqual((answers[0].score, answers[0].colour, answers[0].comment), (100, "green", "All good."))
        self.assertEqual((answers[1].score, answers[1].colour), (60, "yellow"))
        self.assertEqual((answers[2].colour, answers[2].intention, answers[2].counted), ("red", 2, True))

    def test_reminder_once_then_close(self):
        self.Campaign._cron_his_qvp(today=MARCH)
        campaign = self.Campaign.search([("month", "=", MARCH)])
        self.Campaign._cron_his_qvp(today=date(2027, 3, 7))
        self.assertFalse(campaign.reminded)
        self.Campaign._cron_his_qvp(today=date(2027, 3, 8))
        self.assertTrue(campaign.reminded)
        self.Campaign._cron_his_qvp(today=date(2027, 3, 31))
        self.assertEqual(campaign.state, "open", "the last day counts in full")
        self.Campaign._cron_his_qvp(today=date(2027, 4, 1))
        self.assertEqual(campaign.state, "closed")
        late = self._answer_of(campaign, self.employee)
        self._reply(late)
        self.assertEqual((late.state, late.counted), ("done", False))

    def test_qvp_inputs_closed_to_survey_staff(self):
        campaign = self._campaign(self.employee)
        self._reply(self._answer_of(campaign, self.employee), value=2)
        survey_manager = new_test_user(
            self.env, login="survey.manager.qvp", groups="base.group_user,survey.group_survey_manager"
        )
        survey_user = new_test_user(
            self.env, login="survey.user.qvp", groups="base.group_user,survey.group_survey_user"
        )
        for user in (survey_manager, survey_user, self.training_user, self.manager_user, self.talent_user):
            Input = self.env["survey.user_input"].with_user(user)
            Line = self.env["survey.user_input.line"].with_user(user)
            try:
                found = Input.search([("survey_id", "=", self.survey.id)])
                lines = Line.search([("survey_id", "=", self.survey.id)])
            except AccessError:
                continue
            self.assertFalse(found, user.login)
            self.assertFalse(lines, user.login)
        self.assertEqual(self.Answer.with_user(self.talent_user).search([("campaign_id", "=", campaign.id)]).score, 40)
        for user in (self.manager_user, self.director_user, self.employee_user, self.training_user):
            with self.assertRaises(AccessError):
                self.Answer.with_user(user).search([])

    def test_vacataire_left_out_of_campaign(self):
        staff, teacher = self._staff(2, self.dept_a, prefix="Vac")
        teacher.current_version_id.contract_type_id = self.env.ref("his_hr_base.contract_type_dz_vacataire")
        invitees = self.Campaign._his_invitees(self.env.company, MARCH)
        self.assertIn(staff, invitees)
        self.assertNotIn(teacher, invitees)
