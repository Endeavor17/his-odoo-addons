from odoo.tests import TransactionCase, tagged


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

    def test_answer_page_carries_the_class(self):
        arch = self.env.ref("survey.survey_page_fill").get_combined_arch()
        self.assertIn("'o_his_survey' if survey.his_branded", arch)
