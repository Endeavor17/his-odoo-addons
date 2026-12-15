# Website, portal and survey look: implementation plan (PR 1)

**Goal:** one HIS look for every website, portal and survey page.
**Architecture:** `his_website` owns the website/portal sheet and a `page_band` template hooked into
`portal.portal_layout` and the job templates; `his_hr_lifecycle` owns the survey sheet, scoped on
`#wrapwrap.o_survey_background` (set by Odoo on every page of `survey.layout`).
**Spec:** `docs/superpowers/specs/2026-12-15-pages-and-hr03-offer-design.md`

## Global constraints
See the spec. Render every page at 1440 and 390 px, in English and Arabic, and look at it.

## Review focus
- A survey created by any module or by hand gets the look (no flag, no list).
- A survey print or result page prints black on white.
- A job without address, without description, with only a short description.
- Teacher space: no contract, rejected document with its reason, closed renewal.
- Arabic: band, rows and statuses read right to left; numbers and phones stay left to right.

### Task 1: surveys
**Files:** modify `his_hr_lifecycle/static/src/his_survey.scss`, manifests; delete
`his_hr_lifecycle/{models/survey_survey.py,views/survey_templates.xml}`, the four
`data/survey_branding.xml`; rewrite `his_hr_lifecycle/tests/test_survey_branding.py`.
- [ ] Test: a plain survey's start page, its closed page and its print page carry
  `o_survey_background` on `#wrapwrap` (the hook of the sheet); the bundle compiles.
- [ ] Remove the flag, rescope the sheet, style questions, matrix, scale, messages, print, results.
- [ ] Render and look; commit.

### Task 2: website and portal base
**Files:** `his_website/views/{layout,page}_templates.xml`, `static/src/scss/website.scss`, tests.
**Produces:** template `his_website.page_band` (reads `band_title`, `band_crumb_url`, `band_crumb`);
classes `his-card`, `his-row`, `his-status is-done|is-todo|is-wait`; a portal page may set
`his_page_title`.
- [ ] Tests: `/my` has one `h1` in `.his-web-band`; a job without address never shows "Remote" nor
  `TELECOMMUTE`; its short description shows; one Apply without content, two with.
- [ ] Implement, render, commit.

### Task 3: teacher space
**Files:** `his_hr_academic/{views/portal_templates.xml,controllers/portal.py}`, tests.
- [ ] Tests: a missing document is in `.o_his_todo` with its form; an accepted one is not; a renewal
  to answer is in `.o_his_todo`.
- [ ] Implement, render, commit.

### Task 4: translations, review, PR
- [ ] `fr.po` / `ar.po` of touched modules, `helpdesk_mgmt/i18n/ar.po` for portal terms.
- [ ] HANDOFF, full CI replay, one independent review, PR, screenshots to the Director before merge.
