# Teacher application intake Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Odoo academic application form asks what HR sorts on (rank, degree,
modules, weekly hours), HR can sort the pool on it, a mail to a call's alias is
proven to work, and the public page looks like HIS.

**Architecture:** Two selection fields on `hr.applicant` (`his_hr_academic`), read and
checked by the shared form (personal link + `/jobs`). Views get them. A shared header
template (photo, HIS logo) goes on both pages. No n8n change and no migration (new
nullable fields).

**Tech Stack:** Odoo 19, QWeb, `HttpCase` tests, `i18n/fr.po` + `i18n/ar.po`.

**Spec:** `docs/superpowers/specs/2026-12-13-teacher-application-intake-design.md`

## Global Constraints

- English source strings, with French and Arabic in `i18n/fr.po` and `i18n/ar.po`.
  After rebuilding a `.po`, diff it against main: no msgid may disappear.
- Sharp corners: `border-radius: 0` on controls, at most 4px on cards.
- Brand: navy `#003874`, teal `#00acc0`.
- Degree, hours and rank are required **in the web form only**, never as a field or
  database constraint (the 541 imported pool records keep them empty).
- Task gate: the whole-module run passes, with "0 failed, 0 error(s) of N tests"
  (N > 0) and no `ERROR odoo.schema`.

## Review Focus

1. A value posted outside the lists (a forged `degree=phd` or `hours=99`): it must be
   refused as an error, never stored. Covered in Task 1 (`test_unknown_degree_or_hours_refused`).
2. Re-opening the personal link after submitting: the form must show the saved degree
   and hours selected. Covered in Task 1 (`test_saved_answers_shown_again`).
3. The `/jobs` POST without the new answers must create nothing (same rule as missing
   consent). Covered in Task 1 (`test_missing_degree_creates_nothing`, jobs module).
4. A mail with a CV to the call's alias must create one academic applicant, attach the
   CV and send the form link, and nothing for a staff mailbox. Covered in Task 3.
5. Arabic page (RTL): the header must not break, with the logo and title on the
   reading side. Covered by the Task 4 screenshot in `ar_001`.

---

### Task 1: Degree and weekly hours on the form, rank required

**Files:**
- Modify: `his_hr_academic/models/hr_applicant.py`
- Modify: `his_hr_academic/controllers/application.py`
- Modify: `his_hr_academic/views/application_templates.xml` (`application_form`, "Your profile")
- Test: `his_hr_academic/tests/test_application.py`, `his_hr_academic_jobs/tests/test_jobs.py`

**Interfaces:**
- Produces: `hr.applicant.his_acad_degree` Selection, string "Highest Degree", keys in
  this order: `hdr` "University Habilitation (HDR)", `state_doctorate` "State Doctorate",
  `doctorate` "Doctorate (PhD)", `magister` "Magister", `engineer` "State Engineer",
  `master` "Master", `des` "DES", `deua` "DEUA", `licence` "Licence (Bachelor)",
  `other` "Other". Module constant `DEGREES`.
- Produces: `hr.applicant.his_acad_weekly_hours` Selection, string "Weekly Hours
  Available", keys `"3"` … `"12"` (labels "3 h" … "12 h") then `no_limit` "No Limit".
  Module constant `WEEKLY_HOURS`. Comment: `# shortcut: a selection, not an integer; switch to an integer if HR needs "at least N hours"`.
- Produces: form values keys `degree`, `hours` (post names `degree`, `hours`); error keys
  `grade`, `degree`, `hours`; `_form_values` adds `degrees` and `weekly_hours` (lists of
  `(key, label)`).

- [ ] **Step 1: Write the failing tests** in `test_application.py`:
  - `AppMixin._values` gains `"degree": "doctorate", "hours": "6"`.
  - `test_submission_puts_applicant_in_pool` also asserts `his_acad_degree == "doctorate"`, `his_acad_weekly_hours == "6"`.
  - `test_required_choices` (or a new `test_rank_degree_hours_required`): `_values(grade=False)` → `"grade"` in errors; `degree=False` → `"degree"`; `hours=False` → `"hours"`; state stays `form_sent`.
  - `test_unknown_degree_or_hours_refused`: `degree="phd"` → `"degree"`; `hours="99"` → `"hours"`; `grade="XYZ"` → `"grade"`.
  - `TestApplicationPage.test_page_shows_form_and_accepts_post`: post `degree="magister"`, `hours="no_limit"`; assert stored. The page GET contains `name="degree"` and `name="hours"`.
  - `test_saved_answers_shown_again`: after a submission (state `in_pool`, still a form state), GET the link and assert `<option value="magister" selected` (regex tolerant of attribute order).
  - In `his_hr_academic_jobs/tests/test_jobs.py` `_post` data: add `grade="MCA"`, `degree="doctorate"`, `hours="6"`. New `test_missing_degree_creates_nothing`: `_post(degree="")` → no applicant and `his-acad-error-degree` in the page.
- [ ] **Step 2: Run the two modules' tests and see the new ones fail.**
  Run: `U=his_hr_academic,his_hr_academic_jobs <runner> "/his_hr_academic,/his_hr_academic_jobs"`. Expected: FAIL on the new assertions.
- [ ] **Step 3: Implement.** Fields next to `his_acad_grade`. `_his_acad_form_errors` adds `grade` / `degree` / `hours` when the value is not a key of its list. `_his_acad_submit_form` writes `his_acad_degree`, `his_acad_weekly_hours` and the grade (no more silent `False`). Controller: `_values_from_post` and `_form_values` (both branches). Template: in "Your profile", the rank `<select>` becomes `required`, followed by two `required` selects "Highest degree" and "Weekly hours you can teach at HIS", each wrapped in a `div` that gets `his-acad-error his-acad-error-<key>` like `faculty`.
- [ ] **Step 4: Run the tests again.** Expected: PASS, the gate holds for both modules.
- [ ] **Step 5: Commit** `[IMP] RH academique : diplome et heures par semaine au formulaire, rang obligatoire`.

### Task 2: HR sorts the pool on rank, degree and hours, with translations

**Files:**
- Modify: `his_hr_academic/views/hr_applicant_views.xml` (list, search, form)
- Modify: `his_hr_academic/i18n/fr.po`, `his_hr_academic/i18n/ar.po`
- Test: `his_hr_academic/tests/test_application.py`

**Interfaces:**
- Consumes: Task 1 fields.
- Produces: search filters `group_grade`, `group_degree`, `group_hours` (group-by).

- [ ] **Step 1: Write the failing test** `test_pool_views_show_degree_and_hours`: `get_views([(list_id, "list"), (search_id, "search")])` on the academic list and search views; the list arch has `his_acad_degree` and `his_acad_weekly_hours`; the search arch has filters named `group_grade`, `group_degree`, `group_hours`.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement.** List: the two fields after `his_acad_grade` (`optional="show"`). Search: the three group-by filters after `group_faculty`. Form, "Profile" group: the two fields after `his_acad_grade`. Then export the module's terms, rebuild `fr.po` and `ar.po`, and translate every new msgid (field strings, selection labels, form labels, "Weekly hours you can teach at HIS", group-by names). Arabic labels follow the Google Form's wording (شهادة التأهيل الجامعي, دكتوراه دولة, الدكتوراه, الماجيستير, مهندس دولة, الماستر, DES, DEUA, الليسانس, أخرى; "ليست لدي قيود" for No Limit). Diff both files against main: no removed msgid.
- [ ] **Step 4: Run the module tests**, including the language test of `his_access_base` (`U=his_hr_academic,his_access_base`). Expected: PASS.
- [ ] **Step 5: Commit** `[IMP] RH academique : tri du vivier par rang, diplome et heures ; traductions`.

### Task 3: A mail to a teaching call's alias becomes an applicant

**Files:**
- Test: `his_hr_academic/tests/test_application.py` (new class `TestApplicationMail(AppMixin, HisAcadCase)`)
- Modify (only if the test fails): `his_hr_academic/models/hr_applicant.py`

**Interfaces:**
- Consumes: `AppMixin._acad_setup` (`cls.job`), `mail.thread.message_process`.

- [ ] **Step 1: Write the test** `test_mail_to_call_alias_creates_applicant_and_sends_link`: as superuser, set `cls.job.alias_name = "teach-test"` (alias domain from the company, create one `test.example.com` if none). Build a raw multipart mail (`email.message.EmailMessage`) from `Karim Prof <karim.prof@example.dz>` to `teach-test@<domain>` with subject "Candidature" and a PDF attachment `cv.pdf`. Run `self.env["mail.thread"].message_process(False, msg.as_string())`. Assert one `hr.applicant` with `email_from == "karim.prof@example.dz"`, `job_id == cls.job`, `his_is_academic`, `his_acad_state == "form_sent"`, an `ir.attachment` named `cv.pdf` on it, and an outgoing `mail.mail` to that address created by the form-link template (`mail_template_acad_form`).
- [ ] **Step 2: Run it.** Expected: PASS (the 2026-12-11 design says it works). If it fails, fix the root cause in `hr_applicant.py` with a test that pins it, then rerun.
- [ ] **Step 3: Commit** `[TEST] RH academique : courriel a l'alias d'un appel -> candidature + lien du formulaire`.

### Task 4: The page looks like HIS (header photo and logo)

**Files:**
- Create: `his_hr_academic/static/img/teaching_hero.jpg` (from Unsplash `LscaHTQsmIY`, Unsplash License, re-encoded at 1600 px wide, quality ≈ 78, no metadata, ≤ 200 KB)
- Create: `his_hr_academic/static/img/his_logo_white.png` (copy of `his_theme/static/img/his_logo_white.png` resized to 640 px wide: `his_hr_academic` does not depend on `his_theme`)
- Modify: `his_hr_academic/views/application_templates.xml` (new `application_hero`, CSS in `application_style`, called by `application_page`)
- Modify: `his_hr_academic_jobs/views/templates.xml` (`apply_page` calls `application_hero`)
- Modify: `his_hr_academic/README.md` or the module README: photo credit (Vitaly Gariev, Unsplash, `https://unsplash.com/photos/LscaHTQsmIY`, Unsplash License)
- Test: `his_hr_academic/tests/test_application.py`

**Interfaces:**
- Produces: template `his_hr_academic.application_hero`, expects `title` (str) and optional `subtitle`; renders `<header class="his-acad-hero">` with the logo `<img alt="HIS University">` and an `<h1>`.

- [ ] **Step 1: Write the failing test** `test_page_has_the_his_header`: the personal-link page and the `/jobs` apply page (jobs module test) contain `his-acad-hero` and `/his_hr_academic/static/img/his_logo_white.png`; `url_open` of both static files returns 200.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement.** The header is full width with the photo as background (`background-size: cover`, `background-position: right center`) under a navy gradient (`linear-gradient(90deg, #003874 0 45%, rgba(0,56,116,.55) 75%, rgba(0,56,116,.15))`). The white logo sits at top left with a height of about 56px, then the white `<h1>` and subtitle. Minimum height 260px, 200px under 576px. In RTL, the gradient direction and the alignment flip (`[dir=rtl] .his-acad-hero`). A teal rule of 4px sits at the bottom. No rounded corners. The `<h1>` "Teaching at HIS" moves from the page body into the header on both pages. The other states of the personal-link page (invalid, expired, thanks) keep only the logo band, without the photo.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Render and look.** Start a throwaway Odoo on a test copy with both modules and a published call, then take headless Chrome screenshots at 1366×900 and 390×844 of `/jobs/apply/<call>` and of a personal link in `en_US` and `ar_001`. Look at them: the logo is readable, the photo isn't stretched, the text contrast is fine and the Arabic layout is mirrored. Fix and repeat until it's right. Keep the screenshots in the scratch folder for the PR.
- [ ] **Step 6: Commit** `[IMP] RH academique : en-tete HIS (photo, logo) sur la page de candidature`.

### Task 5: Handoff and the full CI replay

**Files:**
- Modify: `docs/HANDOFF.md` (academic HR section: the two new questions, the go-live table of the spec, the two open questions)

- [ ] **Step 1:** Update `docs/HANDOFF.md`.
- [ ] **Step 2:** Lint as in CI: `ruff check`, `ruff format --check` (Markdown included), pylint-odoo on the two modules.
- [ ] **Step 3:** Run the full CI job on a new database (`ci_replay.sh` pattern). Expected: every test passes, the count is at least main's, and there is no `odoo.schema` error.
- [ ] **Step 4: Commit** `[DOC] RH academique : HANDOFF candidatures enseignants`.
- [ ] **Step 5:** Run one independent review of the whole branch, fix what it finds test-first, then push and open the PR.
