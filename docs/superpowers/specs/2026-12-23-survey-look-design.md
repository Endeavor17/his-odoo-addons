# One modern look for every survey

Requested by the user on 2026-12-23: the surveys "feel like they were made for Windows 7"; look at
modern survey products and create one style for existing and future surveys; carry it through to
staging without stopping for approvals.

## Why it looks old
Each page is a small white dialog box on a dark wallpaper: thin answer rows, fields without inner
space, small questions, a grid cut off on a phone. It reads as an installer window.

## What modern products do (looked at live or read, 2026-12-23)
- Typeform: no box. One large question on an open page, large answer tiles, one button, quiet
  arrows in a corner, logo at the top.
- Tally: open white page, very large title, generous line height.
- SurveyMonkey, Qualtrics and Jotform guidance: one question per screen, large touch targets, a simple
  progress bar, no grid on a phone.

## Goals
- Every survey, present and future, with nothing to declare per survey (same hook as PR #142).
- Computer, phone, French, English, Arabic; focus visible on buttons and fields; reduced motion respected.
- Sharp corners, navy and teal, the fonts of his_theme.

## Non-goals
Host screens of live sessions, questions' wording, survey settings, chart colours on the results
page, certificates, e-mails, production.

## Approaches
1. Restyle the box (CSS only): rejected, the box itself is what dates the page.
2. **Chosen:** split page. A navy panel (logo, shapes of the HIS mark, survey title, progress) and an
   open white page with the question. CSS on Odoo's survey layout plus three small template
   inheritances. No JavaScript.
3. An own survey front end: rejected, loses Odoo's validation, conditions, timers and sessions.

## Design
- **Computer:** panel on the start side, wide on the welcome page, narrow during the questions.
  The question is centred vertically, 2 rem, answers are tiles at least 56 px high.
- **Phone:** the panel becomes a 64 px navy bar with the logo and the progress; the main button takes
  the full width; a grid question becomes one block per statement with its answers as tiles.
- **Scale questions:** number tiles, no radio icon, wrapping on a phone.
- **End page:** a check mark, a large "Thank you!", secondary actions under it.
- **Closed, refused, sign-in, session code:** same split page.
- **Print and results:** bar at the top, full width; paper stays white.
- **Wrong message fixed:** the end page of an opinion survey said "You scored 40%. Unfortunately, you
  have failed the test." HIS gives points only to compute averages. The score and the pass or fail
  text now show only when the survey has a question with a correct answer, or is a certification.

## Where
`his_hr_lifecycle` (already the home of the survey style): `static/src/his_survey.scss`,
`views/survey_templates.xml`, `static/src/img/his_survey_mark.svg`. The old wallpaper is removed.
