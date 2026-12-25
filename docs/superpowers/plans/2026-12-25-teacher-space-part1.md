# Teacher Space, Part 1 Implementation Plan

> **For agentic workers:** executed in the authoring session with superpowers:executing-plans; one independent review of the whole
> branch at the end. Steps use checkboxes.

**Goal:** a teacher sees where they stand, fills in a shorter renewal form, knows whom to contact and gets a confirmation mail.

**Architecture:** the model says where the teacher stands (`_his_next_step`), QWeb draws it, CSS and `<details>` open and close the
form, one static script filters the module lists. The contact lives in system parameters read by the portal controller.

**Tech Stack:** Odoo 19, QWeb, plain CSS and JavaScript, no new dependency.

**Spec:** `docs/superpowers/specs/2026-12-25-teacher-space-part1-design.md`

## Global Constraints
- Staging only. No `v*` tag. No name, phone, e-mail or server address in the repository; tests use `@example.dz`.
- The 125 cells of the sheet row and what a given set of choices stores do not change.
- Access rules unchanged. Staff screens unchanged, except the contact settings.
- Source text in English; `fr.po` and `ar.po` complete. Everything works without JavaScript.
- `t-out` of a value that may be False takes `or ''`; no `>` or `&` in an inline `<style>`; no `required` in a hidden part.
- Versions: `his_hr_academic` 19.0.1.13.0, `his_website` 19.0.1.3.0.

## Review Focus
1. "Yes", a bad hour, then "No": the form must still be sent (Task 3).
2. An error with details typed but no module chosen: they are still there, on the same rank (Task 3).
3. A saved answer with a module of another department: still selected when the form opens again (Task 3, by eye in Task 6).
4. The mail template deleted or broken: the answer is stored (Task 5).
5. A WhatsApp number typed as `0…`, `+213…`, `00213…` or without any digit (Task 4).

Tests run with `BASE=ts_base bash ~/sod-fix/t.sh <name> <worktree> his_hr_academic '<tags>'`; several tag sets in parallel with `p.sh`.

---

### Task 1: Where the teacher stands
**Files:** modify `models/his_acad_renewal.py`; create `tests/test_next_step.py`.
**Produces:** `HisAcadRenewal._his_next_step() -> dict | bool`: `{"steps": [(key, mark)], "note": str}`; keys `answer, decision, offer,
contract, signature`; marks `done, current, next, missing` (`missing`: no answer yet; the decision is `done` once an offer or a contract is reached); `steps == []` when the way stops. `False` when
the teacher has a sheet sent or accepted for a semester starting after `next_semester_id`. Notes: `answer, no_answer, decision, no,
no_confirmed, ended, offer, offer_sent, declined, contract, to_sign, signed_by_you, signed, cancelled`.

- [ ] Tests, one per row of the spec table (real records: `RenewalMixin`, a sheet for `next_semester`, contracts by
  `_his_from_lines`), and: an offer sent while the renewal is `answered` or `form_sent` gives `offer_sent`; `ended` with a live
  contract gives the contract, `ended` alone gives `ended`; a signed contract with an amendment `created` gives `contract`; FLP
  sheet and contract only: no `offer` step; a newer FLP sheet does not hide an offer `sent`; decided without answer: `("answer",
  "missing")`; a change offer never counts as the offer; cancelled, then replaced by a new draft: `offer`; an accepted sheet in a
  later semester: `False`. Each of the six sentences after a "no", with `steps == []`. An FLP contract cancelled: `cancelled`. The
  whole `steps` list is asserted, not only the note; `next_semester_id` empty: `False`.
- [ ] Run, see them fail on the missing method. Implement. Run green, commit.

### Task 2: The space
**Files:** modify `views/portal_templates.xml` (`portal_teaching`, `portal_renewal`; create template `portal_path`, expects
`renewal`, `path`, `todo`), `his_website/static/src/scss/website.scss` (`.his-steps`); test `tests/test_portal.py`, `tests/test_next_step.py`.
**Consumes:** `_his_next_step()`.
**Produces:** `<section class="his-card o_his_path">`, `<ol class="his-steps">`, `<li class="is-done|is-current|is-next">`, current one with
`aria-current="step"`; sections `o_his_contracts`, `o_his_attestations`, `o_his_file`, `o_his_sheets`, `o_his_expect`.

- [ ] HTTP tests: a teacher with only an open renewal sees `o_his_todo`, five steps, `o_his_expect` and none of the four boxes;
  after a no, a `o_his_path` without `his-steps` nor `o_his_expect`, with "Change my answer"; a teacher with a contract sees `o_his_contracts` and no `o_his_expect`; a missing document gives the extra line about "To do", none missing
  does not; no `person`, no `o_his_expect`; the renewal page shows the path only once answered; an older renewal is in "Earlier answers".
- [ ] On the renewal page `todo` is False: Faculty Affairs open it with their own login, and "To do" is not on that page.
- [ ] Run, see them fail. Implement. Run green, with the existing `TestPortal`. Commit.

### Task 3: The form
**Files:** modify `views/portal_templates.xml`, `views/application_templates.xml` (style; `data-faculty` on the `<optgroup>`),
`controllers/application.py`, `controllers/portal.py`, `models/his_person.py`, `models/his_acad_renewal.py`; create
`static/src/js/renewal_form.js`; test `tests/test_renewal.py`, `tests/test_renewal_sheet.py`.
**Produces:** `wishes_from_post(post, prefix, count, keep_empty=False)`; `his.person.his_acad_university_id` (Many2one
`his.acad.university`, `ondelete="restrict"`); `_his_home_university(app) -> dict` with `university_id`, `university_other`.

- [ ] Tests: the hidden part holds department, modules, half-days, hours and Campus+, and no `required`, `min` or `max`; its CSS rule and
  the elements it names are both on the page; details typed on rank 2 without a module come back on rank 2 after an error
  (classroom and Campus+); `weekly_hours` of `5.5` and `abc` come back as typed, status 200; one module on rank 1 is accepted; the second choice is a closed `<details>`, open when rank 2 or 3 holds something;
  university order: earlier renewal, application, person, nothing; an archived one falls to the next source; the stored values and the row of a
  full answer posted through the page equal those of `_his_portal_answer` with the same choices.
- [ ] Run, see them fail. Implement.
- [ ] A rank "holds something" when one of its five values is set (0 years counts); after an error with only rank 1 filled, the
  `<details>` stay closed.
- [ ] `renewal_form.js`: on load and on `pageshow`, keep the chosen option whatever its department; on `change` of the department,
  empty the choices outside it with their four answers and show `.his-acad-modules-emptied`; a department without module lists all; modules block `hidden` while no department is chosen.
- [ ] Run green with `TestApplication*`, `TestFormV2*` and `/his_hr_academic_jobs`. Commit.

### Task 4: The contact
**Files:** create `models/res_config_settings.py`, `views/res_config_settings_views.xml`; modify `models/__init__.py`,
`__manifest__.py`, `controllers/portal.py`, `views/portal_templates.xml` (template `contact_box`, inheritance of
`portal.portal_layout`); create `tests/test_contact.py`.
**Produces:** settings `his_teacher_contact_name|phone|whatsapp|email` on parameters `his_hr_academic.contact_name|phone|whatsapp|email`;
`whatsapp_number(text) -> str`; page value `his_contact` (dict or False); `<section class="his-card o_his_contact">`.

- [ ] Tests: nothing set, no box; only the e-mail set, one link and no WhatsApp; all set, on the two teaching pages and `/my/home`; not on
  `/my/home` of a student (portal account with an `etudiant` person) nor of an internal user; `whatsapp_number` of `0555 00 00 00`, `+213 555 00 00 00`, `00213555000000`, `+213 (0)555 00 00 00` is
  `213555000000`, of `none` is empty; an HR Admin who is not administrator neither reads nor writes the four settings.
- [ ] Run, see them fail. Implement. Run green with `/his_hr_dossier` settings tests. Commit.

### Task 5: The mail
**Files:** modify `data/his_acad_renewal_mail.xml`, `models/his_acad_renewal.py`; create `tests/test_renewal_received.py`.
**Produces:** `mail_template_acad_renewal_received`; `_his_confirm_answer(filled_in: bool)`, which re-raises
`ConcurrencyError` and `PG_CONCURRENCY_EXCEPTIONS_TO_RETRY` like `controllers/offer.py`.

- [ ] The sender expression is in the template's own `email_from`; render it first, no mail when it comes out empty, never pass
  `email_from` to `send_mail`. `self.env.flush_all()` before the `try`: an error of the answer itself is never hidden.
- [ ] French and Arabic entries of the template go into the `.po` files here. `test_decision_mails` counts after `_answer()`.
- [ ] Tests (company e-mail set in the test, `his_acad_renewal_tab` set for the sheet row): a company without address and a sender
  written on the template, the mail leaves from it; first answer, one `mail.mail` in `outgoing`, to the teacher, from the company and not from the teacher, with the deadline;
  same answer again, still one; changed answer, two; filled in by Faculty Affairs, the mail says so; an officer of Faculty Affairs answering
  their own form: it does not; no address, or no sender address: no mail and the answer stored; `send_mail` raising, the answer and the sheet row stored; the French and Arabic teachers get their language;
  mail queue woken.
- [ ] Run, see them fail. Implement. Run green. Commit.

### Task 6: Words, looks, delivery
**Files:** `i18n/fr.po`, `i18n/ar.po`, `README.md`, `__manifest__.py` ×2, `docs/HANDOFF.md`.

- [ ] Export the terms, translate, run the language test of `his_access_base`.
- [ ] Look at each screen in Chrome: Arabic at 320, 360, 412 and 1366 px, French and English at 360 and 1366 px; scripts on and off;
  yes, no, error, changed answer, Back button; the application form by personal link and on `/jobs`.
- [ ] Lint (`lint.sh`, eslint). Full CI replay locally. Independent review (Opus 5.6), fix the findings.
- [ ] `docs/HANDOFF.md` (also the line that still says #202 waits). Push, PR, GitHub's full tests green, merge.
- [ ] Staging, before: SMTP record off and no `smtp_server` in the configuration, renewal tab empty on the semester used, W7
  inactive, list of `outgoing` mails. Checks with a fictional teacher: yes, no, error, changed answer, filled in by Faculty Affairs. After:
  delete the mails, rows and records made, list `outgoing` again, only then SMTP on. One fictional teacher stays, access in a
  private file (0600); their answer must reach neither a real person nor the sheet.
- [ ] Memory updated, HIS-MEMORY synced. Report: phone screenshots with a fictional contact, Arabic texts, choices, what was not
  checked, production steps not done.
