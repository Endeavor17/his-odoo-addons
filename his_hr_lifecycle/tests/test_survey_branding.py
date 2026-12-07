from odoo.tests import HttpCase, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSurveyBranding(TransactionCase):
    def test_hr_surveys_are_branded(self):
        for xmlid in (
            "his_hr_lifecycle.survey_contract_evaluation",
            "his_hr_lifecycle.survey_followup_recruit",
            "his_hr_lifecycle.survey_followup_manager",
            "his_hr_lifecycle.survey_exit_interview",
        ):
            self.assertTrue(self.env.ref(xmlid).his_branded, xmlid)

    def test_other_survey_keeps_odoo_look(self):
        survey = self.env["survey.survey"].create({"title": "Other survey"})
        self.assertFalse(survey.his_branded)

    def test_missing_survey_is_skipped(self):
        # Questionnaire noupdate supprime par la RH : la mise a jour ne doit pas planter.
        self.env["survey.survey"]._his_brand(["his_hr_lifecycle.does_not_exist"])

    def test_copy_keeps_the_look(self):
        # Chaque session de formation recoit une copie du questionnaire modele.
        survey = self.env.ref("his_hr_lifecycle.survey_contract_evaluation")
        self.assertTrue(survey.copy().his_branded)


@tagged("post_install", "-at_install")
class TestSurveyBrandingPage(HttpCase):
    def _page(self, branded):
        survey = self.env["survey.survey"].create(
            {
                "title": "Page",
                "access_mode": "public",
                "users_login_required": False,
                "his_branded": branded,
                "question_and_page_ids": [(0, 0, {"title": "Q", "question_type": "text_box"})],
            }
        )
        answer = survey._create_answer(user=self.env.ref("base.public_user"), check_attempts=False)
        res = self.url_open(f"/survey/start/{survey.access_token}?answer_token={answer.access_token}")
        self.assertEqual(res.status_code, 200)
        return res.text

    def test_hr_page_is_branded_and_keeps_odoo_markup(self):
        html = self._page(True)
        self.assertIn("o_his_survey", html)
        self.assertIn("wrap o_survey_wrap d-flex", html)

    def test_other_page_is_untouched(self):
        html = self._page(False)
        self.assertNotIn("o_his_survey", html)
        self.assertIn("wrap o_survey_wrap d-flex", html)
