# Renewal answers to the Faculty Affairs sheet — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each renewal answer in Odoo becomes one row of the tab "SPRING 27 I RENEW ENGAGEMENT (Form)", in the
sheet's own format, appended by n8n.

**Architecture:** shared profile/Campus+ mixin on applicant and renewal; a pure row builder
(`models/his_acad_sheet_row.py`, column map + value strings); a queue model with `pending`/`confirm`; n8n W7.

**Tech Stack:** Odoo 19, QWeb, n8n 2.x (HTTP + Code nodes), Google Sheets API v4.

**Spec:** `docs/superpowers/specs/2026-12-20-renewal-sheet-writeback-design.md`

## Global Constraints

- Column map and value strings exactly as in the spec table; strings copied from the Google Form (constants in
  `his_acad_sheet_row.py`), row width 365 (A..NA).
- `his_hr_academic` 19.0.1.7.0 → 19.0.1.8.0; new nullable columns only.
- UI source English + fr/ar po; no secret in the repo; the W7 write node hard-wired to spreadsheet
  `1XlZqABMs1tWV7TnaeFIkVJTiHvaBF-uot_b522F0wu4` and tab `SPRING 27 I RENEW ENGAGEMENT (Form)`.
- Queue methods callable only by `group_acad_integration` or superuser (`_check_integration`).

## Review Focus

- A teacher answers "no": profile row with J = "no" text, no module/hours/campus cells.
- A wish whose module has no course (no level) and a 4th wish in one department.
- An answer changed twice before n8n runs: only the last row is pending.
- n8n appended but could not confirm: next run must not append the same row again (dedupe by A|D).
- A renewal answered before this change (no profile) still opens and can be answered again.

---

### Task 1: Profile mixin shared by applicant and renewal

**Files:** Create `his_hr_academic/models/his_acad_profile.py` (`his.acad.profile.mixin`, AbstractModel); modify
`hr_applicant.py` (fields + `_his_acad_campus_error` + Campus+ write move to the mixin), `his_acad_renewal.py`
(inherit mixin; add `his_acad_phone` Char, `his_acad_grade` Selection(rank), `faculty_id` M2o `his.faculty`
"Department", `answered_at` Datetime, `online_wish_ids` O2m wish domain online), `models/__init__.py`.

**Produces:** mixin methods `_his_acad_profile_errors(values) -> list[str keys]` (`name_ar, university,
specialization, years`), `_his_acad_campus_error(values) -> bool` (unchanged logic), `_his_acad_profile_vals(values)
-> dict` (profile fields), `_his_acad_campus_vals(values) -> (dict fields, list online wish commands)`.

- [ ] Existing applicant tests stay green (pure move) — run `TestApplicantV2,TestApplication,TestApplicationPage`.
- [ ] Commit.

### Task 2: Renewal survey asks the whole form

**Files:** `his_acad_renewal.py` (`_his_portal_answer`), `controllers/portal.py`, `views/application_templates.xml`
(extract `profile_fields` and `campus_fields` sub-templates; application_form calls them), `views/portal_templates.xml`,
`views/his_acad_renewal_views.xml`; tests `tests/test_renewal_sheet.py`.

Renewal values keys added: `name_ar, phone, grade, university_id, university_other, university_pick,
specialization, years_teaching, faculty_id, campus, online_wishes, <CAMPUS_FIELDS>, tool_ids`.
Errors (messages): profile missing → "Complete your profile: …"; department missing on "yes"; Campus+ error on "yes".
"no" requires the profile only and clears modules, hours, days, Campus+.
Prefill (no answer yet): `name_ar` ← person.nom_arabe, `grade` ← person.rang_academique, `phone` ← person.phone,
`specialization` ← person.specialite; university/specialization/years ← latest applicant with
`his_acad_person_id = person` when set.

- [ ] Tests: yes with full profile + campus stored; no with profile only stored (modules cleared); missing name_ar
  refused (state unchanged); prefill from person; portal HTTP post with profile + `lang_1` fields → answered.
- [ ] RED, implement, GREEN, commit.

### Task 3: Row builder

**Files:** Create `his_hr_academic/models/his_acad_sheet_row.py`: constants (column map, strings) and
`renewal_row(renewal) -> list[str]` (365 cells); tests in `tests/test_renewal_sheet.py`.

- [ ] Tests: MI teacher yes with 3 wishes + campus MI → cells A (format `\d{4}-\d\d-\d\d \d\d:\d\d:\d\d`), B..M,
  N/AW/CF modules `L1-<name>`, AU..DO, ME..MG, MV..MX language strings, KK/KL, KM..KT, LS..MC; SEGC wishes → DY/MT/MU,
  FV/HT/JQ, MK.., MY..; ST wish → DP + no language cell; 4 wishes in one department → 3 written; "no" answer → only
  A..J; hours unknown → K text; days → "السبت, الأحد"; days unknown → text; years 0 → "لاتوجد لدي خبرة في التعليم";
  wish years 10 → "أكثر من 10 سنوات"; rank PRO → Odoo label; module without course → name only; width 365.
- [ ] RED, implement, GREEN, commit.

### Task 4: Queue + n8n endpoints

**Files:** Create `his_hr_academic/models/his_acad_sheet_row.py` model `his.acad.sheet.row` (or a sibling file
`his_acad_sheet_queue.py`), access CSV (hr read, integration read), menu + list view under Configuration, data
nothing; hook in `_his_portal_answer` (queue after a successful answer).

**Produces:** `his.acad.sheet.row.pending(limit=50) -> [{"id", "key", "values"}]`, `confirm(done_ids, errors=None)`.

- [ ] Tests: answer queues one pending row; second answer supersedes it; pending refused to a plain/HR user,
  allowed to integration; confirm marks done; 5 errors → error + Faculty Affairs to-do; key = A|D.
- [ ] RED, implement, GREEN, commit.

### Task 5: n8n W7 + docs + i18n + full checks

**Files:** `deploy/n8n/w7_renewal_sheet.json`, `deploy/n8n/README.md` (row), `docs/HANDOFF.md`, fr/ar po,
`his_access_base` policy list if needed.

- [ ] W7: Schedule 15 min → HTTP pending (Odoo credential) → IF empty stop → HTTP GET values A:D of the tab →
  Code: drop rows whose key exists, build append body → HTTP POST values:append (USER_ENTERED, INSERT_ROWS) →
  HTTP confirm all ids. Settings: timeout 600 s, error workflow W0.
- [ ] i18n rebuild (af_po.py), lint, module tests (his_hr_academic, his_hr_academic_jobs, his_access_base),
  final review, PR, merge, staging auto -u, rolled-back smoke.
- [ ] Staging end to end: import W7 (inactive), commit one fictional renewal answer on staging, run W7 once,
  check the tab has the row (count + marker only), check the queue line is done.
