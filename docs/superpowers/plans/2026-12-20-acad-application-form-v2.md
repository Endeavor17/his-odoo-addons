# Teacher application form v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The website / personal-link teacher application form and the renewal survey ask the
questions of the academics' Spring '27 Google Form (per-module details, "can't say yet", profile,
optional Campus+), and HR sees and filters the answers.

**Architecture:** Extend `hr.applicant`, `his.acad.wish` and `his.acad.renewal` with new fields;
one shared wish-validation helper on `his.acad.wish`, one shared post parser in the application
controller, one shared QWeb sub-template for the per-module questions used by both forms.

**Tech Stack:** Odoo 19, QWeb, `odoo.tests` (HisAcadCase / HttpCase).

**Spec:** `docs/superpowers/specs/2026-12-20-acad-application-form-v2-design.md`

## Global Constraints

- UI source in English, `i18n/fr.po` + `i18n/ar.po` for every new term; an existing msgid needs the new `#:` reference.
- `his_hr_academic` version 19.0.1.6.0 → 19.0.1.7.0; all new columns nullable, no migration script.
- Validation server side only; nothing stored when one error.
- Classroom wishes max 3 (`MAX_WISHES = 3`), online wishes max 2 (`MAX_ONLINE_WISHES = 2`), import keeps 6 (`IMPORT_MAX_WISHES = 6` in `his_acad_import.py`).
- Yes/no answers are Selection `[("yes", "Yes"), ("no", "No")]` (`YES_NO`), empty = not asked.
- Wish language selection `WISH_LANGS = [("ar","Arabic"),("fr","French"),("en","English"),("ar_en","Arabic and English"),("fr_en","French and English")]`.
- Weekly hours gains `("unknown", "Can't say yet")`.
- Python comments in French (unaccented ASCII), code in English.

## Review Focus

- A re-displayed form after an error keeps every per-module answer (rank by rank) and the Campus+ answers → HTTP test re-posts with one error and checks the selected options (Task 3).
- An applicant says Campus+ "no" but sent Campus+ fields → nothing Campus+ stored (Task 2).
- Same module as classroom and online wish → error, nothing stored (Task 2).
- An old applicant (6 wishes, no v2 fields) opens the personal link → page renders, shows the first 3 wishes (Task 3).
- Arabic page (`?lang=ar_001`) renders the new sections without a 500 (Task 3).

---

### Task 1: Models, data, access

**Files:**
- Create: `his_hr_academic/models/his_acad_university.py` (`his.acad.university`: name Char required, sequence, active; `_order = "sequence, name"`) and `his.acad.digital.tool` (name Char translate, sequence) in the same file.
- Create: `his_hr_academic/data/his_acad_university_data.xml` (DONE, 108 records), `his_hr_academic/data/his_acad_digital_tool_data.xml` (6 records `tool_lms` "Learning management systems (Moodle)", `tool_visio` "Zoom / Teams / Google Meet", `tool_video` "Lecture video recording", `tool_quiz` "Interactive quizzes (Kahoot / Quizizz / Blooket)", `tool_ai` "Artificial intelligence tools", `tool_other` "Others"; noupdate).
- Modify: `his_hr_academic/models/hr_applicant.py` (constants above + fields), `his_acad_wish.py`, `his_acad_renewal.py`, `his_acad_import.py` (IMPORT_MAX_WISHES), `models/__init__.py`, `__manifest__.py`, `security/ir.model.access.csv`.

**Interfaces — Produces:**
- `hr.applicant`: `his_acad_name_ar` Char, `his_acad_university_id` M2o, `his_acad_university_other` Char, `his_acad_specialization` Char, `his_acad_years_teaching` Integer, `his_acad_days_unknown` Boolean, `his_acad_campus` Selection YES_NO, `his_acad_flipped_level` Selection (`never`,`heard`,`superficial`,`limited`,`good`), `his_acad_flipped_definition` Text, `his_acad_redesigned` YES_NO, `his_acad_digital_concerns` Text, `his_acad_digital_handling` Text, `his_acad_recorded_before` YES_NO, `his_acad_recording_ok` YES_NO, `his_acad_level_ar/fr/en` Selection LANG_LEVELS (`unspecified`,`none`,`basic`,`conversational`,`fluent`), `his_acad_tool_ids` M2m `his.acad.digital.tool`, `his_acad_online_wish_ids` One2many on wish domain `[("online","=",True)]` (read-only display) — `his_acad_wish_ids` keeps all wishes.
- `his.acad.wish`: `taught_before`, `in_specialty` YES_NO; `language` WISH_LANGS; `years_taught` Integer; `online` Boolean.
- `his.acad.renewal`: `hours_unknown`, `days_unknown` Boolean.
- `his.acad.wish._his_clean(wishes, limit, online=False) -> list | None`: `wishes` = list of dicts `{"module_id": int, "taught_before": str, "in_specialty": str, "language": str, "years_taught": int|None}`; returns the ranked `(0, 0, vals)` commands, or None when: empty, more than `limit`, duplicate module, inactive/unknown module, any detail missing/invalid (years 0..10).
- Access: read `base.group_user` + `base.group_portal` + `base.group_public`? NO: controllers read in sudo → read `base.group_user`, write/create/unlink `group_acad_hr`.

- [ ] Step 1: test `test_wish_clean` in new `tests/test_form_v2.py` (HisAcadCase): valid list → 2 commands ranked 1,2 with details; None for `[]`, 4 items with limit 3, duplicate module, `years_taught=11`, `language="xx"`, missing `taught_before`.
- [ ] Step 2: run, expect failure (no `_his_clean`).
- [ ] Step 3: implement models, data, access, manifest (data files after daypart data, version 19.0.1.7.0).
- [ ] Step 4: run `~/sod-fix/t.sh af1 <worktree> his_hr_academic /his_hr_academic` → test passes (+ access-policy test of his_access_base when run in Task 6).
- [ ] Step 5: commit.

### Task 2: Applicant validation and submit

**Files:** Modify `his_hr_academic/models/hr_applicant.py`; Test `his_hr_academic/tests/test_application.py` (helper `_values`), `tests/test_form_v2.py`.

**Interfaces — Consumes:** `_his_clean`. **Produces:** values dict keys used by Task 3:
`faculty_id, specialty_id, grade, degree, hours, wishes (list of wish dicts), wishes_text, daypart_ids, days_unknown, consent, phone, name_ar, university_id (int, 0 = none/other), university_other, specialization, years_teaching (int|None), campus ("yes"|"no"|False), online_wishes, flipped_level, flipped_definition, redesigned, concerns, handling, recorded_before, recording_ok, level_ar, level_fr, level_en, tool_ids (list[int])`.
Error keys: existing `faculty, modules, dayparts, consent, grade, degree, hours` + `name_ar, phone, university, specialization, years, campus`; `languages` disappears.
`hr.applicant._his_acad_online_modules() -> his.academic.module` (active modules having a course in mode digital/flipped, sudo).

- [ ] Step 1: tests (test_form_v2 `TestApplicantV2`): full valid submit stores every field + wish details + `teach_*` = union of languages (`ar_en` + `fr` → ar, fr, en all true... `ar_en`→ar+en, `fr`→fr); `days_unknown=True, daypart_ids=[]` accepted; `hours="unknown"` accepted; each new required key missing → exactly that key; university "other" without text → `university`, with text → stored, id ignored when text and id both given? (id kept, text cleared); `campus="no"` + campus fields → none stored; `campus="yes"` with nothing → `campus`; online module not in online set → `campus`; same module classroom and online → `campus`; `campus` False while online modules exist → `campus`; no online modules in DB → campus not required. Update `_values` helper to the new shape (module_ids kw converted to wishes with `taught_before="yes", in_specialty="yes", language="fr", years_taught=2`), adapt `test_more_than_six_modules_refused` (limit 3), `test_required_choices` (languages gone), submission test (teach flags from language).
- [ ] Step 2: run, expect failures.
- [ ] Step 3: implement `_his_acad_form_errors` / `_his_acad_submit_form` (writes `his_acad_wish_ids` = `[(5,0,0)] + classroom + online (online=True)`; Campus+ fields cleared when not "yes").
- [ ] Step 4: run module tests, all pass.
- [ ] Step 5: commit.

### Task 3: Website form (shared template + controllers)

**Files:** Modify `his_hr_academic/views/application_templates.xml` (application_form + new `wish_fields` sub-template + style), `his_hr_academic/controllers/application.py`, `his_hr_academic_jobs/controllers/jobs.py` (nothing if it only uses `_values_from_post`/`_form_values`), Test `his_hr_academic/tests/test_application.py` (HTTP), `his_hr_academic_jobs/tests/test_jobs.py`.

**Interfaces — Produces:** `wishes_from_post(post, prefix, count) -> list[dict]` (module-level in controllers/application.py, reused by portal.py): fields `<prefix>module_<r>`, `<prefix>taught_<r>`, `<prefix>inspec_<r>`, `<prefix>lang_<r>`, `<prefix>years_<r>` (prefix "" classroom, "o" online); a rank without module is skipped. Template `his_hr_academic.wish_fields` expects `prefix`, `rank`, `w` (dict), `mods` (modules), `grouped` (bool, optgroup by faculty).
`_form_values` adds: `universities`, `online_modules`, `tools`, `flipped_levels`, `lang_levels`, `wish_langs`, `online_ranks`.

- [ ] Step 1: HTTP tests: page shows `name="name_ar"`, `name="university_id"`, `value="other"`, `name="lang_1"`, `<optgroup`; full post incl. per-module answers → in pool with details; post with missing consent re-displays with `taught_1` "yes" checked and `lang_1` selected; old applicant with 6 wishes renders 200; `?lang=ar_001` page 200 with `dir="rtl"`; /jobs post with the new fields creates the applicant (update `_post` data), missing `name_ar` creates nothing.
- [ ] Step 2: run, expect failures.
- [ ] Step 3: implement template (sections: About you / Your profile / Availability / Modules / Campus+ (only `t-if="online_modules"`) / consent; yes-no as radios without preselection) and controller parsing (`years_teaching`/`years_taught` "" → None).
- [ ] Step 4: run, pass; screenshot `/his/acad/application/<token>` en + ar with the local UI driver and look at it.
- [ ] Step 5: commit.

### Task 4: Renewal survey

**Files:** Modify `his_acad_renewal.py` (`_his_portal_answer`), `controllers/portal.py`, `views/portal_templates.xml` (`portal_renewal`), `views/his_acad_renewal_views.xml`; Test `tests/test_renewal.py`.

**Interfaces — Consumes:** `_his_clean`, `wishes_from_post`, `wish_fields`. Renewal values: `continue_wish, wishes, daypart_ids, days_unknown, weekly_hours, hours_unknown, comment`.

- [ ] Step 1: tests: yes + wishes with details + `hours_unknown=True, weekly_hours=0` → answered, hours 0, `hours_unknown`; yes + wish missing language → error, state form_sent; yes + no hours and no box → error; `days_unknown` stored; "no" clears wishes, hours_unknown False. Update `test_answer_stores_wishes_ranked` to the wishes shape. HTTP test (if one exists for the portal page) posts `lang_1` etc.
- [ ] Step 2: run, fail. - [ ] Step 3: implement. - [ ] Step 4: run, pass. - [ ] Step 5: commit.

### Task 5: HR screens

**Files:** Modify `his_hr_academic/views/hr_applicant_views.xml`, `his_acad_renewal_views.xml`; Test `tests/test_application.py::test_pool_views_show_degree_and_hours` (extend).

- [ ] Step 1: test: list arch contains `his_acad_university_id`, `his_acad_years_teaching`; search arch contains filters `taught_before` and `campus`, group `group_university`; form arch contains `his_acad_online_wish_ids` and page `campus`.
- [ ] Step 2: fail. - [ ] Step 3: implement (Profile group: name_ar, university, other, specialization, years with `invisible="not his_acad_university_id and not his_acad_university_other"`, days_unknown; wish list columns taught_before, in_specialty, language, years_taught `invisible="not language"`; classroom list domain `[("online","=",False)]` via a second O2m `his_acad_classroom_wish_ids`? NO: keep one list, add `online` column; Campus+ page `invisible="his_acad_campus != 'yes'"`). - [ ] Step 4: pass. - [ ] Step 5: commit.

### Task 6: Translations, docs, full checks

**Files:** `his_hr_academic/i18n/fr.po`, `ar.po`, `his_hr_academic_jobs/i18n/*.po` if terms move, `his_hr_academic/README.md` (form section), `docs/HANDOFF.md` (one paragraph).

- [ ] Step 1: export the module pot on the branch base, add fr + ar for every new msgid (and `#:` refs of existing ones); diff against main for removed msgids.
- [ ] Step 2: `~/sod-fix/lint.sh` → LINT-OK.
- [ ] Step 3: module tests his_hr_academic + his_hr_academic_jobs + his_access_base → 0 failed, test count > 0.
- [ ] Step 4: full CI replay `~/sod-fix/ci.sh af <snapshot worktree>` → 0 failed.
- [ ] Step 5: commit; whole-branch review by a fresh reviewer; fix; push; PR; merge on green; staging auto -u; rolled-back smoke.
