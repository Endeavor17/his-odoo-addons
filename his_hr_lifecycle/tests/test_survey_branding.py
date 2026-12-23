from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestSurveyLook(HttpCase):
    """his_survey.scss vise #wrapwrap.o_survey_background, qu'Odoo pose sur chaque page de
    questionnaire : aucun questionnaire n'a besoin d'etre declare pour avoir les couleurs HIS."""

    def _survey(self, *questions, **vals):
        # Un questionnaire cree a la main, par personne en particulier.
        return self.env["survey.survey"].create(
            {
                "title": "Any survey",
                "access_mode": "public",
                "question_and_page_ids": [
                    (0, 0, q) for q in questions or [{"title": "Q", "question_type": "text_box"}]
                ],
                **vals,
            }
        )

    def _answer(self, survey):
        return survey._create_answer(user=self.env.ref("base.public_user"), check_attempts=False)

    def _assert_hook(self, url):
        res = self.url_open(url)
        self.assertEqual(res.status_code, 200, url)
        self.assertRegex(res.text, r'<div id="wrapwrap"[^>]*class="[^"]*\bo_survey_background\b', url)
        self.assertIn("his-survey-panel", res.text, url)
        self.assertIn("his_logo_white.png", res.text, url)
        return res.text

    def test_every_page_of_any_survey_has_the_hook(self):
        survey = self._survey()
        answer = self._answer(survey)
        html = self._assert_hook(f"/survey/start/{survey.access_token}?answer_token={answer.access_token}")
        self.assertIn("o_survey_form", html)
        self.assertRegex(html, r"his-survey-panel-title[^>]*>Any survey<")
        self._assert_hook(f"/survey/print/{survey.access_token}?answer_token={answer.access_token}")
        answer._mark_done()
        self.assertIn("o_survey_finished", self._assert_hook(f"/survey/{survey.access_token}/{answer.access_token}"))
        # Page sans questionnaire : le code d'une session.
        self._assert_hook("/s")
        survey.active = False
        self._assert_hook(f"/survey/start/{survey.access_token}")
        self.authenticate("admin", "admin")
        self.assertIn("o_survey_result", self._assert_hook(f"/survey/results/{survey.id}"))

    def test_grid_cells_carry_their_answer(self):
        # Sur telephone la grille perd ses en-tetes : chaque case affiche son propre libelle.
        survey = self._survey(
            {
                "title": "Grid",
                "question_type": "matrix",
                "suggested_answer_ids": [(0, 0, {"value": "Rather agree"})],
                "matrix_row_ids": [(0, 0, {"value": "Row"})],
            },
            questions_layout="one_page",
        )
        answer = self._answer(survey)
        answer._mark_in_progress()
        html = self.url_open(f"/survey/{survey.access_token}/{answer.access_token}").text
        self.assertIn('data-label="Rather agree"', html)

    def _end_page(self, correct):
        survey = self._survey(
            {
                "title": "Q",
                "question_type": "simple_choice",
                "suggested_answer_ids": [
                    (0, 0, {"value": "Low", "answer_score": 1}),
                    (0, 0, {"value": "High", "answer_score": 5, "is_correct": correct}),
                ],
            },
            scoring_type="scoring_without_answers",
        )
        answer = self._answer(survey)
        answer._save_lines(survey.question_ids, str(survey.question_ids.suggested_answer_ids[0].id))
        answer._mark_done()
        return self.url_open(f"/survey/{survey.access_token}/{answer.access_token}").text

    def test_opinion_survey_never_fails_anyone(self):
        html = self._end_page(correct=False)
        self.assertIn("Thank you!", html)
        self.assertNotIn("You scored", html)
        self.assertNotIn("failed the test", html)

    def test_quiz_keeps_its_score(self):
        html = self._end_page(correct=True)
        self.assertIn("You scored", html)
        self.assertIn("failed the test", html)

    def test_style_bundle_compiles(self):
        asset = self.env["ir.qweb"]._get_asset_bundle("survey.survey_assets", js=False)
        self.assertIn("his_survey_mark.svg", "".join(a.raw.decode() for a in asset.css()))
        self.assertEqual(asset.css_errors, [])
