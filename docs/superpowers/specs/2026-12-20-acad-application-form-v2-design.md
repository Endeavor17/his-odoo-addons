# Teacher application form v2 (academics' Spring '27 form) — design

Date: 2026-12-20. Modules: `his_hr_academic`, `his_hr_academic_jobs`.

## Intent

The academics sent an updated Google Form, "HIS FACULTY | RENEWAL FORM" (Spring '27,
`docs.google.com/forms/d/14lU06Nn04qQG4md8gDoJH3JNNNlQ-dbJFcc7pEnpvrg`). It asks teachers for a
richer profile and, for each module they wish to teach, whether they taught it before, whether it is
in their specialization, the language and the years they have taught it. It also has an optional
Campus+ part (online / flipped teaching).

HR wants the same richer profile from every teacher so they can stop running Google Forms.
**User decision 2026-12-20:** one set of questions, two entry points:

- **New applicants** answer it on the website (`/jobs/apply/<teaching call>`, and the personal
  link `/his/acad/application/<token>`, which share the template `his_hr_academic.application_form`),
  without the "will you continue?" question.
- **Current teachers** answer through the existing renewal survey in the teacher space
  (`/my/teaching/renewal/<id>`), which gets the new per-module details and the "can't say yet"
  choices.

## Goals

1. The website/personal-link form asks every question of the Google Form except "will you
   continue", and keeps what HIS already relies on (CV upload on /jobs, highest degree, consent).
2. Each wished module carries: taught before (yes/no), in my specialization (yes/no), teaching
   language, years teaching it.
3. "Can't say yet" exists for weekly hours and for availability, in both forms.
4. The Campus+ part is optional on the website form; when the applicant says yes, its questions
   become required.
5. HR sees the new answers on the academic applicant form and can filter / group the CV pool by
   home university, years of university teaching and "taught a wished module before".
6. fr / ar / en like today.

## Non-goals

- No change to the W6 CV-pool import (n8n): imported rows simply leave the new fields empty.
- The renewal survey does not ask the profile questions (Arabic name, university, ...): current
  teachers are already known; only the module details and the "can't say yet" choices are added.
- No migration of existing applicants' answers: old applicants keep their 6 wishes and empty new
  fields; the form asks the new questions the next time it is filled.
- No change to the academic rank list (it is the `his.person.rang_academique` referential); the
  Google Form's 6 ranks all map onto it.
- No module lists copied from the Google Form: modules come from the catalogue
  (`his.academic.module`), which already holds the Spring 2027 modules.

## Anti-goals

- A public form that stores an answer that fails validation (all checks stay server side, nothing
  stored when there is one error, like today).
- Breaking an existing applicant or renewal record on upgrade (all new fields nullable).
- A teacher who answers "can't say yet" being blocked from submitting.

## The questions (website / personal link)

Order follows the Google Form. **Bold** = new. R = required.

About you (on /jobs only, as today): full name (Latin) R, e-mail R, CV R, captcha.

Profile:
- **Full name in Arabic** R — `his_acad_name_ar` Char(128).
- Phone — **now R** (`partner_phone`, as today).
- Academic rank R (existing list).
- Highest degree R (kept: HR sorts on it, decision 2026-12-13).
- **Home university** R — `his_acad_university_id` Many2one to a new model `his.acad.university`
  (name, active), loaded with the Google Form's 109 institutions (names as given, Arabic). The list
  has a last choice "Other (not in the list)"; when chosen, **`his_acad_university_other`** Char(256)
  becomes R. A selected university + an "other" text = the text is ignored.
- **Exact specialization** R — `his_acad_specialization` Char(256), free text (the existing optional
  "Specialty" select stays as is).
- **Years of university teaching** R — `his_acad_years_teaching` Integer, input 0–60
  (0 = no experience).
- Department you wish to teach in R (existing).

Availability:
- Weekly hours R — existing selection `WEEKLY_HOURS` gains **`("unknown", "Can't say yet")`**.
- Half-days (existing 12 dayparts) — **plus a checkbox `his_acad_days_unknown` "I can't say yet: it
  depends on my timetable at my home university"**. R = at least one half-day OR this box.

Modules you wish to teach (classroom):
- **Up to 3** (was 6), first choice first; at least 1 R. Dropdowns grouped by department
  (`<optgroup>` per faculty). Free-text "other modules" stays.
- For each chosen module, R: **taught before** (yes/no), **in my specialization** (yes/no),
  **language** (Arabic / French / English / Arabic and English / French and English),
  **years teaching it** (0–9, "10 or more" stored as 10).
- The old "Languages you teach in" checkboxes are removed from the form; `his_acad_teach_ar/fr/en`
  are set at submit as the union of the wishes' languages (the import still writes them directly).

Campus+ (online teaching), optional:
- **Interested in teaching on Campus+?** yes/no, R (`his_acad_campus` Boolean; default no).
- If yes, R:
  - **Up to 2 online modules** (at least 1): modules that have a course in mode `digital` or
    `flipped` in any semester; same four per-module questions. Stored as wishes with
    **`online = True`**.
  - **Prior knowledge of flipped learning** — selection: never heard / heard of it / superficial /
    limited / good (`his_acad_flipped_level`).
  - **Flipped learning in your own words** — Text (`his_acad_flipped_definition`).
  - **Redesigned a course for online/blended learning?** yes/no (`his_acad_redesigned`).
  - **Main concerns about digital teaching platforms** — Text (`his_acad_digital_concerns`).
  - **How did you handle them?** — Text (`his_acad_digital_handling`).
  - **Already appeared in teaching recordings?** yes/no (`his_acad_recorded_before`).
  - **Comfortable appearing in teaching recordings?** yes/no (`his_acad_recording_ok`).
  - **Level in Arabic / French / English** — one selection each: not specified / none / basic /
    conversational / fluent (`his_acad_level_ar/fr/en`).
  - **Digital tools already used** — at least one of: LMS (Moodle), Zoom/Teams/Meet, lecture video
    recording, interactive quizzes (Kahoot/Quizizz/Blooket), AI tools, others
    (`his_acad_tool_ids` Many2many to a new data model `his.acad.digital.tool`, 6 records,
    translatable names).
- If no: none of these is stored (cleared at submit).

Consent R (existing).

Yes/no questions are radio buttons with no preselection, so a forgotten answer is an error, not a
silent "no".

## Wish model changes (`his.acad.wish`)

New fields: `taught_before` and `in_specialty` Selection (`yes`, `no`; empty = not asked, so
old or imported wishes do not read as "no"), `language` Selection (`ar`, `fr`, `en`, `ar_en`,
`fr_en`), `years_taught` Integer (0–10, shown only when `language` is set, i.e. the wish was
answered with the v2 form), `online` Boolean.
Existing constraint `UNIQUE(applicant_id, module_id)` stays: the same module cannot be both a
classroom and an online wish (error "campus" if so, the Campus+ block is highlighted).

`MAX_WISHES` becomes 3 for classroom wishes; online wishes max 2 (`MAX_ONLINE_WISHES`). Both forms
use them. The W6 CV-pool import keeps its own limit of 6 (`IMPORT_MAX_WISHES`).

## Renewal survey (`/my/teaching/renewal/<id>`)

- Module choices: up to 3, each with the same four questions (required when the teacher answers
  "yes, I continue").
- Weekly hours: the number input stays (1–40) **plus a checkbox "I can't say yet"**
  (`hours_unknown` Boolean on `his.acad.renewal`); a "yes" needs a number OR the box.
- Half-days: **plus "I can't say yet"** (`days_unknown` Boolean); not required today and stays
  optional.
- The Programme head's renewal form view shows the wish details and the two boxes.

## HR side

- Academic applicant form view: a "Profile" group gets Arabic name, university (+ other),
  specialization, years of teaching, days unknown; the wishes list shows the four details and
  `online`; a "Campus+" page (visible when `his_acad_campus`) shows the Campus+ answers.
- CV pool list: optional columns university, years of teaching.
- CV pool search: field university; filters "Taught a wished module before"
  (`his_acad_wish_ids.taught_before = True`), "Interested in Campus+"; group by university.
- Renewal form view: wish details + the two "can't say yet" boxes.
- Access: the new models are reference data — read for internal users and for public/portal
  through sudo in the controllers (as for dayparts); write for `group_acad_hr`. They must be added
  to the `his_access_base` shared-reference policy test if it lists such models (see
  `TestPolitiqueAcces`, failed once in PR 7 for a new model).

## Decisions after the builder check (2026-12-20, my calls; the user asked not to be prompted)

- **Renewal scope stays as approved** (module details + "can't say yet"). The profile and Campus+
  questions are NOT asked of current teachers in this change: `his.person` has no university / years
  fields and no Campus+ data, so asking them would mean a shared mixin and doubling the renewal
  work. Follow-up candidate, listed in the PR.
- **Campus+ team gets no access** to applicants: Campus+ is a separate entity; HR (Faculty Affairs)
  and programme heads read the answers with their current rights.
- **"Not asked" ≠ "no":** wish yes/no answers are Selections (empty = not asked); the years columns
  are hidden for rows without a v2 answer (`invisible` on the cell: university empty for the
  applicant, language empty for a wish).
- **Online wishes match teaching needs like classroom wishes** (needs have no mode); the need
  matching and the sheet prefill are unchanged.
- Arabic name stays on the applicant (not copied to `his.person.nom_arabe`).
- If no active module has a digital/flipped course, the Campus+ block is not shown; a "yes" is then
  impossible and nothing is required.
- "Other (not in the list)" is a form choice (`value="other"`), not a university record; the data
  file holds the 108 institutions (`data/his_acad_university_data.xml`, `noupdate="1"`).

## Constraints

- Odoo 19, the module conventions: UI source in English + `i18n/fr.po` + `i18n/ar.po`; a msgid that
  already exists needs the new `#:` reference (trap paid in PR #132).
- Validation stays in `hr.applicant._his_acad_form_errors` (one error key per section, used for the
  red highlight) and `his.acad.renewal._his_portal_answer`.
- Version bump `his_hr_academic` 19.0.1.6.0 → 19.0.1.7.0 (new fields only, no data migration
  needed; the university and tool records come from a data file, `noupdate="1"`).
- Pages render in fr/ar/en; RTL in Arabic (existing `dir` handling).
- No JavaScript is required: the Campus+ block and the "other university" box are always shown,
  with a line saying when they are required. A small optional script that hides the Campus+ block
  until "yes" is the builder's call (must degrade to the visible block without JS).

## Approaches considered

1. **Extend the existing form + wish model (chosen).** One template shared by /jobs and the
   personal link, the wish model gains per-module columns, the renewal survey reuses them. Smallest
   change, keeps the HR screens and the CV-pool search working.
2. **Replace the form by an Odoo Survey (survey module).** Branching and grids for free, but the
   answers land in `survey.user_input` lines, not on the applicant: HR's filters, the shortlist on a
   need (`his_acad_wish_ids.module_id`) and the import would all have to read survey answers.
   Rejected.
3. **Keep the Google Form and import its sheet with n8n (like W6).** No form work, but two places to
   apply, no CV upload, no consent record, and HR keeps the Google Form they want to drop. Rejected.

## Left to the builder

- Field labels and help texts (English source, then fr/ar), section headings, the order inside a
  section.
- Exact markup of the per-module sub-questions (a small card per rank is fine).
- Whether the "Other (not in the list)" choice is a record or an empty value + the text box, as long
  as the rule above holds.
- Tests: extend `test_application.py`, `test_jobs.py` and the renewal portal tests (new required
  answers, "can't say yet", Campus+ yes/no, union of languages, max 3 / max 2, same module twice).
