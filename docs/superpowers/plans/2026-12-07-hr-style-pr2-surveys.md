# HR style PR 2 (survey pages) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The 7 HR surveys open on a HIS answering page: navy wallpaper behind a white question card, HIS name, teal progress, large sharp answer buttons, no "Powered by Odoo", no A-E key hints.

**Architecture:** A boolean `his_branded` on `survey.survey` (set on the 7 HR surveys by data) adds the class `o_his_survey` to `#wrapwrap` through an inherit of `survey.layout`; the wallpaper is the survey's native `background_image`. SCSS in `survey.survey_assets`, all under `.o_his_survey`. Other surveys keep the Odoo look.

**Tech Stack:** Odoo 19 survey QWeb templates, SCSS, PNG wallpaper.

**Spec:** `docs/superpowers/specs/2026-12-07-hr-redesign-step3-style-design.md`

## Global Constraints

- Sharp corners on controls (radius 0), card radius <= 4px; navy `#003874`, teal `#00acc0`.
- Logical properties, no uppercase or letter-spacing (Arabic).
- English source + fr.po + ar.po.

## Review Focus

- A non-HR survey (any company survey) renders exactly as before.
- Phone 390x844: question card fills the width, answers are tappable rows, no horizontal scroll.
- Arabic survey (lang_id ar_001): RTL card, progress and buttons mirror.
- Start page, question page, matrix question (QVP uses scales), done page all branded.
- The confidentiality line (QVP) stays visible.

---

### Task 1: Branded flag, layout class, wallpaper

**Files:** `his_hr_base/models/survey_survey.py` (or the module that already depends on `survey`; check which HR module is lowest with `survey` in depends), its `__manifest__.py`, `views/survey_templates.xml`, `static/src/img/survey_wallpaper.png`, data writes for the 7 surveys in their own modules (`his_hr_qvp`, `his_hr_training`, `his_hr_lifecycle` x4, `his_hr_recruitment`).

- [ ] Field `his_branded = fields.Boolean()` on `survey.survey`; data `<function model="survey.survey" name="write">` setting `his_branded=True` and `background_image` on each HR survey (noupdate records: a function call reapplies on update).
- [ ] Inherit `survey.layout`: `#wrapwrap` gets `o_his_survey` when `survey and survey.his_branded`; hide `.o_survey_brand_message` promotion part for branded surveys.
- [ ] Test: render `survey.survey_page_fill` for an HR survey contains `o_his_survey`; for a plain survey it does not.

### Task 2: Survey SCSS

**Files:** `<module>/static/src/his_survey.scss` in `survey.survey_assets`.

- [ ] Card: white, 4px radius, shadow, max-width 760px, centred; header with the HIS name.
- [ ] Answers: full-width sharp rows, hover teal border, selected navy fill; `.o_survey_choice_key` hidden.
- [ ] Progress: teal bar; buttons sharp navy.
- [ ] Render QVP start, a question, done page at 1440x900 and 390x844, fr and ar.

### Task 3: Translations, CI, review, PR (as PR 1).
