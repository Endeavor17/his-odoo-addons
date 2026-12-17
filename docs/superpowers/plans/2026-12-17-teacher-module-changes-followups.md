# Teacher module changes: follow-ups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the eight points PR #161 set aside, so screens, print, pay and mails agree after a change.

**Architecture:** Fixes in the shared code of `his_hr_academic` (`_his_set_rates`, `_his_refresh_documents`,
`action_offer_again`, one teacher-email helper), each behind a test written first. One migration (19.0.1.6.0).

**Tech Stack:** Odoo 19, Python, QWeb, py3o reports; local bench `~/sod-fix/t.sh`, `ci.sh`.

**Spec:** `docs/superpowers/specs/2026-12-17-teacher-module-changes-followups-design.md`

## Global Constraints
- Module `his_hr_academic`, manifest version `19.0.1.6.0`.
- English source strings; every new msgid in `i18n/fr.po` and `i18n/ar.po` with its `#:` reference.
- Writes through buttons in sudo; company rule (`check_access("write")`) and separation checks unchanged.
- No attachment is deleted.
- Tests: `~/sod-fix/t.sh <name> <worktree> his_hr_academic <tags>`; check the class appears in the log.

## Review Focus
- A teacher with two offers on one contract (first offer + accepted change) whose contract is cancelled:
  "Prepare a New Offer" must show once and copy both offers' open lines. Pinned in Task 1.
- A cancelled main contract with an HR-06 amendment holding change lines: the amendment's lines are copied too. Pinned in Task 1.
- A replacing line for a *different* module must not inherit the exception rate. Pinned in Task 3.
- The public answer failing must leave the offer `sent` and its link working. Pinned in Task 8.
- A FLP key already written with the same kind must not be queued again on each reprint. Pinned in Task 6.

---

### Task 1: "Prepare a New Offer" copies the current teaching

**Files:** Modify `his_hr_academic/models/his_acad_sheet.py` (`action_offer_again`). Test `tests/test_module_changes.py`.

- [ ] **Step 1: failing tests**
  - `test_offer_again_copies_current_teaching`: `_main("Again Current")`, accept a change adding `mod_b`
    and a change replacing the first line with `mod_a` at 3 h; drop nothing else. Cancel the contract
    (`action_cancel(reason="x")` as hr). Assert the change offer and the first offer both have
    `can_offer_again`; call it on the first offer; new offer lines = {(mod_a, 3.0), (mod_b, 1.5)}
    (module, hours_lecture), no replaced line copied; afterwards `can_offer_again` is False on both
    offers and both have `replaced_by_id == new`.
  - `test_offer_again_leaves_dropped_and_flp_lines_out`: two modules, drop `line_a` with 4 h, cancel;
    new offer has only `mod_b`.
- [ ] **Step 2:** run, expect FAIL (both lines copied / second offer still offers again).
- [ ] **Step 3: implement.** Lines to copy = `(contracts | amendments).line_ids` where `contracts =
  self.line_ids.contract_id` and `amendments` = contracts with `parent_id in contracts`, filtered
  `not drop_state and not flp_key and sheet_id.state == "accepted"`, sorted by id. After create, set
  `replaced_by_id = new` on every sheet of the copied lines plus `self` that has none yet.
- [ ] **Step 4:** run, PASS. **Step 5:** commit `[FIX] his_hr_academic : a new offer copies the teaching in force`.

### Task 2: Change offers and cancelled contracts

**Files:** `models/his_acad_sheet.py` (`_his_check_replacements`), `models/his_acad_contract.py` (`action_cancel`). Test `tests/test_module_changes.py`.

- [ ] **Step 1: failing tests**
  - `test_change_offer_refused_once_the_contract_is_cancelled`: `_main`, change adding `mod_b`, cancel
    the contract; `action_submit` raises `UserError` matching "Prepare a New Offer".
  - `test_cancel_waits_for_a_sent_change_offer`: `_main`, change adding `mod_b`, `_send_offer(change)`
    (not answered); `action_cancel` raises `UserError` matching `change.offer_number`; after
    `change.sudo()._his_answer(False)` the cancel works.
- [ ] **Step 2:** run, expect FAIL.
- [ ] **Step 3: implement.** In `_his_check_replacements`, for a sheet with `source == "change"`: if
  `changes_id.line_ids.contract_id` is non-empty and all cancelled, raise
  "The contract of %s was cancelled: use Prepare a New Offer on %s instead." In `action_cancel`, before
  writing: search sheets `source="change", state="sent"` with person/semester of the contracts being
  cancelled (`todo`); if any, raise "%(teacher)s has a change offer waiting for an answer (%(offers)s):
  take it back before cancelling the contract."
- [ ] **Step 4:** run, PASS. **Step 5:** commit.

### Task 3: A replacing line keeps the replaced line's exception rate

**Files:** `models/his_acad_sheet.py` (`_his_set_rates`). Test `tests/test_module_changes.py`.

- [ ] **Step 1: failing test** `test_replacing_line_keeps_an_exception_rate`: `_main`; give the first
  line an exception (`hourly_rate = grid + 500`, `rate_reason = "Senior"` in sudo, before contract or by
  sudo write). Change with two lines: one replacing it with `mod_a` (3 h), and for the other module case
  a second `_main` whose line has an exception and is replaced by `mod_b`. After `action_submit`:
  the same-module line has `hourly_rate == old rate` and `"Senior" in rate_reason`; the other-module
  line has `hourly_rate == grid_rate` and no reason.
- [ ] **Step 2:** FAIL. **Step 3:** in `_his_set_rates`, after the domain is set and when the line keeps
  no exception of its own: if `replaces_line_id.module_id == module_id`, same `rate_domain`, and the
  replaced line's `rate_reason`, copy `hourly_rate` and set `rate_reason = "Carried over from <offer
  number or name>: <reason>"`. **Step 4:** PASS. **Step 5:** commit.

### Task 4: Contract totals and annex label follow the printed lines

**Files:** `models/his_acad_sheet.py` (line: `effective_hours`, `effective_amount` non-stored, in the
labels compute, amount under `PAY_GROUPS`), `models/his_acad_contract.py` (`annex_label` from
`print_line_ids`), `views/his_acad_contract_views.xml` (module list sums the two new fields instead of
`planned_hours` / `planned_amount`). Test `tests/test_module_changes.py`.

**Produces:** `his.acad.sheet.line.effective_hours: Float`, `effective_amount: Float` = planned for an
open line, hours taught (x rate) for a dropped one, 0 for a replaced one; `_his_effective_hours()` stays
the source of the hours.

- [ ] **Step 1: failing tests** `test_line_effective_figures` (open / dropped 6 h / replaced → hours
  18/6/0, amounts planned/6×rate/0; sum of `effective_amount` == `contract.total_amount`) and
  `test_annex_label_follows_printed_lines` (a contract whose only flipped-content line is dropped at 0 h
  → `annex_label == ""`).
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS. **Step 5:** commit.

### Task 5: Drop mail like the offer mail

**Files:** `models/his_acad_sheet.py` (new `HisAcadSheet._his_teacher_email() -> str|False` = applicant
`email_from` or person email, used by `action_send` and the drop). Test `tests/test_module_changes.py`.

- [ ] **Step 1: failing tests** `test_drop_mail_falls_back_to_the_application_email` (person without
  email, applicant with one → one `mail.mail` to the applicant address, `model` False) and
  `test_drop_without_address_says_so` (no address → no mail, the line's steps hold
  "Teacher not told: no email address").
- [ ] **Step 2:** FAIL. **Step 3:** send with `email_values={"email_to": email, "model": False,
  "res_id": False, "reply_to": user or company email_formatted}`; skip and log when no address.
  **Step 4:** PASS (and `test_programme_head_drops_a_module` still passes). **Step 5:** commit.

### Task 6: A reprint queues the contract kind of new FLP rows

**Files:** `models/his_acad_contract.py` (new `_his_queue_contract_kind()`, called by `action_generate`
and `_his_refresh_documents`). Test `tests/test_flp.py`.

- [ ] **Step 1: failing test** `test_row_joining_a_printed_contract_queues_its_kind`: a generated contract
  from a FLP row, a second FLP row (new key) joins it through the import; the write-back queue holds a
  pending `contract` row for the new key; the first key has exactly one queue row (not queued again).
- [ ] **Step 2:** FAIL. **Step 3:** queue a key unless a `pending` or `done` row with the same column and
  value exists. **Step 4:** PASS with `TestFlp`, `TestWriteback`. **Step 5:** commit.

### Task 7: Wording and migration 19.0.1.6.0

**Files:** `views/his_acad_contract_views.xml` (button "Ask for the Documents"),
`models/his_acad_contract.py` (log "Documents requested"), `views/his_acad_drop_wizard_views.xml`
(placeholder "Why? Faculty Affairs and the programme head read it; the teacher's mail names only the
module."), `__manifest__.py` (19.0.1.6.0), new `migrations/19.0.1.6.0/post-migrate.py`
(`UPDATE his_acad_contract SET pdf_id = NULL WHERE state IN ('checked','sent','documents','complete')
AND pdf_id IS NOT NULL`). Tests: any test asserting "Contract sent" updated; new
`test_send_logs_documents_requested`.

- [ ] Steps: test → FAIL → change → PASS → commit. The migration is proven in Task 9's upgrade check.

### Task 8: Public answer that fails, and the test gaps

**Files:** `controllers/offer.py` (`answer`: `with request.env.cr.savepoint()` around `_his_answer`;
on exception `_logger.exception` and `_page(sheet, error="failed")`), `views/offer_templates.xml`
(message when `error == 'failed'`: "Your answer could not be recorded. Try again later, or contact
Faculty Affairs."). Tests `tests/test_offer.py` (`TestOfferPage`), `tests/test_module_changes.py`.

- [ ] **Step 1: failing tests**
  - `test_answer_that_fails_records_nothing` (HttpCase): patch `HisAcadContract._his_refresh_documents`
    to raise; POST accept on a change offer whose contract is generated → 200, page contains
    "could not be recorded", sheet still `sent`, token unchanged.
  - `test_http_accept_of_a_change_reprints` (HttpCase): generated contract, change adds `mod_b`, POST
    accept → contract `pdf_id` changed, state unchanged.
  - `test_contract_with_every_line_dropped_renders`: generate, drop both lines at 0 h → no error,
    new `pdf_id`.
  - `test_send_refused_when_the_replaced_line_was_dropped`: change replacing line A submitted, then A
    dropped in sudo (`drop_state` written directly), `action_send` raises.
- [ ] Steps 2-5: FAIL (first only; the others may pass at once: keep them as guards) → implement →
  PASS → commit.

### Task 9: Translations, HANDOFF, full checks

- [ ] fr/ar for every new msgid (`po.py`/`po2.py`), `#:` refs; diff the po against main for removed msgids.
- [ ] `docs/HANDOFF.md`: the follow-ups line under PR #161's section.
- [ ] Module run (all `/his_hr_academic`), lint, full CI replay `ci.sh` on a snapshot, upgrade check
  from main with old-order contracts holding `pdf_id` (migration clears it, files remain).
- [ ] One independent whole-branch review; fix Critical/Important test-first.
- [ ] Push, PR, green CI, merge, staging auto -u to 19.0.1.6.0, rolled-back smoke.
