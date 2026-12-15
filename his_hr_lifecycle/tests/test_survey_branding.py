from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestSurveyLook(HttpCase):
    """his_survey.scss vise #wrapwrap.o_survey_background, qu'Odoo pose sur chaque page de
    questionnaire : aucun questionnaire n'a besoin d'etre declare pour avoir les couleurs HIS."""

    def _assert_hook(self, url):
        res = self.url_open(url)
        self.assertEqual(res.status_code, 200, url)
        self.assertRegex(res.text, r'<div id="wrapwrap"[^>]*class="[^"]*\bo_survey_background\b', url)
        return res.text

    def test_every_page_of_any_survey_has_the_hook(self):
        # Un questionnaire cree a la main, par personne en particulier.
        survey = self.env["survey.survey"].create(
            {
                "title": "Any survey",
                "access_mode": "public",
                "question_and_page_ids": [(0, 0, {"title": "Q", "question_type": "text_box"})],
            }
        )
        answer = survey._create_answer(user=self.env.ref("base.public_user"), check_attempts=False)
        html = self._assert_hook(f"/survey/start/{survey.access_token}?answer_token={answer.access_token}")
        self.assertIn("o_survey_form", html)
        self._assert_hook(f"/survey/print/{survey.access_token}?answer_token={answer.access_token}")
        answer._mark_done()
        self.assertIn("o_survey_finished", self._assert_hook(f"/survey/{survey.access_token}/{answer.access_token}"))
        survey.active = False
        self._assert_hook(f"/survey/start/{survey.access_token}")
        self.authenticate("admin", "admin")
        self.assertIn("o_survey_result", self._assert_hook(f"/survey/results/{survey.id}"))

    def test_style_bundle_compiles(self):
        asset = self.env["ir.qweb"]._get_asset_bundle("survey.survey_assets", js=False)
        self.assertIn("his_logo_white.png", "".join(a.raw.decode() for a in asset.css()))
        self.assertEqual(asset.css_errors, [])
