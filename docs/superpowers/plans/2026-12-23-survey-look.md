# Plan: one modern look for every survey

Spec: `docs/superpowers/specs/2026-12-23-survey-look-design.md`. One PR, branch `feature/survey-look`.

1. Tests first (`his_hr_lifecycle/tests/test_survey_branding.py`): panel and title on every page, answer label on
   grid cells, no score on an opinion survey, score kept on a quiz. See them fail.
2. `views/survey_templates.xml`: panel in `survey.layout`, label in `survey.question_matrix`, score condition in
   `survey.survey_fill_form_done`.
3. `his_survey.scss` rewritten, mark drawn as SVG, wallpaper deleted, version bumped.
4. Look at every page: 1440 and 390 px, en, fr, ar; every question type, selected, error, end, closed, print,
   results; no sideways scroll. Answer one survey to the end in a real browser.
5. Module tests, lint, one independent review, PR, merge, staging check, HANDOFF.
