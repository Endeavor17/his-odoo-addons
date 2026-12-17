# Teacher module changes until signing: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a teacher's modules can be added, changed, regrouped or dropped until the contract goes to the director, and the contract, pay and attestation follow automatically.

**Architecture:** all in `his_hr_academic`. A sheet line gains a drop state (`dropped` / `replaced`) and hours taught. The contract prints only the lines still taught. A new offer source `change` replaces or adds lines. `_his_from_lines` joins lines to an open contract of the right kind. A contract that already has a PDF is re-rendered in place. Generation moves after "File Complete".

**Tech Stack:** Odoo 19, py3o (ODT templates rendered through LibreOffice), Python unittest (`TransactionCase`, tags `post_install`, `-at_install`).

**Spec:** `docs/superpowers/specs/2026-12-17-teacher-module-changes-design.md`

## Global Constraints
- English source strings plus `i18n/fr.po` and `i18n/ar.po`. Every new msgid carries its `#:` reference line.
- Contracts, offers and lines change state only through buttons in sudo. New Odoo-set fields go in `LINE_PROTECTED` / `SHEET_PROTECTED`.
- Programme heads never read pay fields (`PAY_GROUPS`). Hours are not pay.
- Nobody acts on their own teaching line: `own_persons(env)` (`models/his_person.py`).
- An accepted rate never changes (`rate_locked`).
- No change to the live Google Sheets.
- Module version `19.0.1.5.0`, migration folder `migrations/19.0.1.5.0/`.
- Tests: `~/sod-fix/t.sh <name> <worktree> his_hr_academic <tags>`. Full CI replay `~/sod-fix/ci.sh` before the PR. Lint: `lint.sh` from the worktree root.

## Shared names (used across tasks)
- `models/his_acad_contract.py`: `OPEN_STATES = ("created", "checked", "documents", "complete", "generated", "convened")` (changes allowed). `BEFORE_PRINT = ("created", "checked", "documents", "complete")` (rates and home university still editable).
- `his.acad.sheet.line` fields (all in `LINE_PROTECTED`): `drop_state = Selection([("dropped", "Dropped"), ("replaced", "Replaced")])`, `hours_taught = Float`, `drop_reason = Text`, `dropped_on = Date`, `dropped_by_id = Many2one("res.users")`. Editable on a draft change offer: `replaces_line_id = Many2one("his.acad.sheet.line", string="Replaces")`.
- `his.acad.sheet.line.is_printed` (computed, not stored): `not drop_state or (drop_state == "dropped" and hours_taught > 0)`.
- `his.acad.sheet.line._his_effective_hours()`: `hours_taught` when dropped, 0 when replaced, else `planned_hours`.
- `his.acad.contract.print_line_ids` (computed Many2many of the printed lines, sorted by id).
- `his.acad.contract._his_refresh_documents()`: re-renders PDF and Word for the contracts in `("generated", "convened")`, sets `pdf_id`, logs "Contract regenerated", and moves no state.
- Sheet source `("change", "Change")`, field `changes_id = Many2one("his.acad.sheet", string="Changes Offer")` (in `SHEET_PROTECTED`).
- Test file for the new behaviour: `tests/test_module_changes.py`, class `TestModuleChanges(OfferMixin, HisAcadCase)` with `_contract_setup()`.

## Review Focus
1. A teacher clicks "accept" on a change offer after Faculty Affairs sent the batch to the director: the batch guard must have refused the send. Test `test_batch_waits_for_a_pending_change_offer`.
2. Two drops of the same line (double click, two officers): the second is refused, and the hours are not changed twice. Test `test_line_is_dropped_once`.
3. A change offer whose "Replaces" names another teacher's line, a line of another semester, an FLP line or a dropped line is refused at hand-over and at send. Test `test_replaces_only_an_open_line_of_the_same_teacher`.
4. A teacher's last taught module is dropped: the contract stays, prints no module line, and Faculty Affairs can still cancel it. Test `test_contract_with_no_taught_line_stays_cancellable`.
5. A pay run collected before a drop: the next collect pays the hours taught and keeps no stale planned hours. Test `test_collect_after_drop_pays_hours_taught`.

---

### Task 1: Drop fields, printed lines and contract labels

**Files:**
- Modify: `his_hr_academic/models/his_acad_sheet.py` (line fields, `is_printed`, `_his_effective_hours`, `hours_label`, `LINE_PROTECTED`)
- Modify: `his_hr_academic/models/his_acad_contract.py` (`print_line_ids`, `_compute_doc_labels`, `_compute_total_amount`)
- Modify: `his_hr_academic/report/acad_contract_hr04.odt`, `acad_contract_hr05.odt`, `acad_contract_hr06.odt` (loop `line in objects.print_line_ids`)
- Create: `his_hr_academic/tests/test_module_changes.py`, registered in `tests/__init__.py`

**Interfaces:**
- Produces: the shared line fields, `is_printed`, `_his_effective_hours()`, `print_line_ids`.

- [ ] **Step 1: Write the failing tests** in `test_module_changes.py`. Set the fields in sudo on a contract made with `_make(self._sheet(person, modes=("classroom", "classroom"), modules=[self.mod_a, self.mod_b]))`. If `mod_b` does not exist in the fixtures, create a second module in `setUpClass` like `mod_flp`.
  - `test_printed_lines_leave_out_untaught_drops`: line A dropped with `hours_taught=0`, line B open → `contract.print_line_ids == B`. Line A then dropped with 6 h → `print_line_ids == A | B`. A replaced line is never printed.
  - `test_contract_labels_count_hours_taught`: A (1.5 h x 12 = 18 h planned) dropped with 6 h, B open with 18 h → `weekly_lecture_label == "1.5"` (B only), `semester_hours_label == "24"`, `modules_label` holds both module names. `A.hours_label == "6"`. `total_amount == 6 * A.hourly_rate + B.planned_amount`.
  - `test_drop_fields_are_odoo_only`: the `hr` user writing `drop_state` or `hours_taught` on a line raises `AccessError`.
- [ ] **Step 2: Run them and check they fail** (fields missing). Command: `t.sh mc1 <worktree> his_hr_academic /his_hr_academic:TestModuleChanges`.
- [ ] **Step 3: Implement.** Add the fields to `LINE_PROTECTED`. `hours_label` prints `hours_taught` when `drop_state == "dropped"` (add the field to the `@api.depends`). In `_compute_doc_labels`, the module names and the loop use the printed lines. The weekly totals use the lines with no `drop_state`. The semester total is the sum of `_his_effective_hours()`. In `_compute_total_amount`, use `hours_taught * hourly_rate` for dropped lines, 0 for replaced lines, `planned_amount` otherwise (depends on `line_ids.drop_state` and `line_ids.hours_taught`). In each contract ODT, edit the `for` attribute of the loop from `objects.line_ids` to `objects.print_line_ids`. Unzip `content.xml`, replace, and re-zip with `mimetype` stored first and uncompressed (same as the existing generators).
- [ ] **Step 4: Run the tests (PASS), and also `TestContractDocs`** (`/his_hr_academic:TestContractDocs`) to prove the ODTs still render.
- [ ] **Step 5: Commit** `[IMP] his_hr_academic : a teaching line can be dropped or replaced; the contract prints the lines still taught`.

### Task 2: Contract steps in HR's order (documents first, print at the end)

**Files:**
- Modify: `his_hr_academic/models/his_acad_contract.py` (`STATES` order, `action_send`, `action_generate`, `action_notify`, `action_handed`, `write` checks, `OPEN_STATES`, `BEFORE_PRINT`)
- Modify: `his_hr_academic/models/his_acad_sheet.py` (line `write`: rate window becomes `BEFORE_PRINT`)
- Modify: `his_hr_academic/views/his_acad_contract_views.xml` (buttons and pages)
- Modify: `his_hr_academic/data/his_acad_contract_mail.xml` (the "contract sent" mail no longer mentions an attached contract)
- Create: `his_hr_academic/migrations/19.0.1.5.0/pre-migration.py`. Bump `__manifest__.py` to `19.0.1.5.0`.
- Modify tests that walk the old order: `tests/test_contract_file.py`, `test_contract_docs.py`, `test_contract_signing.py`, `test_portal.py`, `test_pay_run.py`, `test_attestation*.py` (any helper that calls generate before send).

**Interfaces:**
- Produces: `OPEN_STATES`, `BEFORE_PRINT`. New order: `created -> checked -> (send) documents -> complete -> (generate) generated -> (convene) convened -> signing -> signed -> [copies] -> [notified] -> [handed]`.

- [ ] **Step 1: Write the failing tests** in `test_module_changes.py`:
  - `test_send_asks_for_pieces_without_a_contract`: from `checked`, `action_send` succeeds, the state is `documents` or `complete`, `pdf_id` is empty, and the sent mail has no attachment.
  - `test_generate_comes_after_the_file`: `action_generate` raises `UserError` at `checked`, and works at `complete` (state `generated`, `pdf_id` set). `action_convene` raises at `complete` and works at `generated`.
  - `test_steps_after_signing_are_optional`: from `signed`, `action_notify` works without copies, and `action_handed` works from `signed` (with a scan). Writing the copy boxes works in `signed`, `notified` and `handed`.
  - `test_rates_and_university_until_print`: an FLP line's rate and `home_university` can be written at `documents` and `complete`, and raise at `generated`.
- [ ] **Step 2: Run them and check they fail.**
- [ ] **Step 3: Implement.**
  - Reorder `STATES` so the status bar follows the new order. Keep the unused `sent` value right after `checked`.
  - `action_send` checks `checked`, requests the pieces and sends the mail with no attachment.
  - `action_generate` checks `complete`.
  - `action_convene` checks `generated`.
  - `action_notify` checks `signed` or `copies`. `action_handed` checks `signed`, `copies` or `notified`.
  - The copy fields can be written in any of `signed`, `copies`, `notified`, `handed`, and `handover_scan` the same way.
  - `home_university` and the line `RATE_FIELDS` window use `BEFORE_PRINT`. The rate error message becomes "The rate changes before the contract is printed, never after."
  - Views: Send visible at `checked`, Generate at `complete`, Convene at `generated`, Notify at `signed` or `copies`, Handed at `signed`, `copies` or `notified`. The Pieces page is hidden only in `created` and `checked`.
  - Mail body: "Faculty Affairs ask for your documents below; your contract will be printed for signing." (keep the template's existing tone, en source).
  - Pre-migration: `UPDATE his_acad_contract SET state = 'checked' WHERE state = 'generated'`. The files stay attached. Make it idempotent.
- [ ] **Step 4: Run the whole module** (`t.sh mc2 <worktree> his_hr_academic /his_hr_academic`) and fix the helpers of the existing tests that walked the old order. A test's meaning never changes, only its order of steps.
- [ ] **Step 5: Commit** `[IMP] his_hr_academic : documents are asked first, the contract is printed for signing, copies and handover are optional`.

### Task 3: Lines join an open contract; a printed contract is regenerated

**Files:**
- Modify: `his_hr_academic/models/his_acad_contract.py` (`_his_from_lines`, `_his_render_files` split out of `action_generate`, `_his_refresh_documents`)
- Modify: `his_hr_academic/models/his_acad_import.py` (`_his_flp_upsert` window, refresh after an update)

**Interfaces:**
- Consumes: `OPEN_STATES` (Task 2).
- Produces: `_his_refresh_documents()`, `_his_render_files()` (renders and attaches PDF and Word, returns the PDF attachment).

- [ ] **Step 1: Write the failing tests:**
  - `test_later_module_joins_the_open_contract`: a contract at `documents`, then a second accepted sheet for the same teacher with a classroom line → no HR-06, and the line is on the main contract. With the main contract `signed`, the same lines give an HR-06 (unchanged behaviour).
  - `test_other_kind_joins_an_open_amendment`: a classroom teacher gets a flipped line (HR-06 created), then a second flipped line → it joins that HR-06 while the HR-06 is open.
  - `test_printed_contract_is_regenerated`: a contract at `convened` with `pdf_id`, then a line joins → `pdf_id` changed, the state is still `convened`, the old PDF attachment still exists, and a step "Contract regenerated" is logged.
  - `test_flp_row_updates_until_signing`: an FLP line on a contract at `complete` is updated by a changed W1 row (no review message), and at `signing` the row goes to review with the existing message.
- [ ] **Step 2: Run them and check they fail.**
- [ ] **Step 3: Implement.**
  - In `_his_from_lines`, replace `main.state == "created"` with `main.state in OPEN_STATES`.
  - Lines of the other kind (and annex 02) join an open HR-06 of that main contract (`parent_id = main`, `kind = "hr06"`, `state in OPEN_STATES`, the oldest first), otherwise a new HR-06 is created as today.
  - The contracts that received lines and are in `("generated", "convened")` get `_his_refresh_documents()`.
  - `_his_render_files()` is the rendering loop of `action_generate`, without the state change and without the FLP write-back queue. `action_generate` calls it, then sets the state and queues the write-back as today.
  - In `_his_flp_upsert`, `("created", "checked")` becomes `OPEN_STATES`. After an in-place update, call `line.contract_id._his_refresh_documents()`.
- [ ] **Step 4: Run the module tests (PASS), including `TestFlp`.**
- [ ] **Step 5: Commit** `[IMP] his_hr_academic : a module accepted before signing joins the open contract, which is reprinted`.

### Task 4: Pay and attestations follow the drop

**Files:**
- Modify: `his_hr_academic/models/his_acad_pay.py` (collect domain, `_his_compute`, `_his_inputs`)
- Modify: `his_hr_academic/models/his_acad_attestation.py` (`_his_sources`)

**Interfaces:**
- Consumes: the line fields (Task 1).

- [ ] **Step 1: Write the failing tests** (reuse the pay-run helpers of `tests/test_pay_run.py`):
  - `test_dropped_line_pays_hours_taught`: a signed contract, line dropped with 6 h at 3,000 DA, Registrar progress 0.5 and 1 absence → the pay line has `hours_due == 6`, `amount == 18000`, no gap.
  - `test_untaught_or_replaced_lines_are_not_paid`: lines dropped with 0 h, or replaced, produce no pay line.
  - `test_collect_after_drop_pays_hours_taught` (Review Focus 5): collect, then drop the line in sudo, then collect again → one pay line for it, paid on the hours taught.
  - `test_attestation_leaves_out_untaught_modules`: an ended semester, a module dropped with 0 h does not appear, and a module dropped with 6 h does.
- [ ] **Step 2: Run them and check they fail.**
- [ ] **Step 3: Implement.**
  - The collect domain adds `"|", ("drop_state", "=", False), "&", ("drop_state", "=", "dropped"), ("hours_taught", ">", 0)`, and so does `_his_sources`.
  - In `_his_compute`, add a first branch for `sl.drop_state == "dropped"`: `hours_due = sl.hours_taught`, `amount = sl.hours_taught * line.hourly_rate`, and no gap.
  - `_his_inputs` appends `|{drop_state}|{hours_taught:g}` only when `drop_state` is set, so stored justifications of untouched lines stay valid.
- [ ] **Step 4: Run the module tests (PASS).**
- [ ] **Step 5: Commit** `[IMP] his_hr_academic : pay and attestations count the hours taught of a dropped module`.

### Task 5: Drop button

**Files:**
- Modify: `his_hr_academic/models/his_acad_sheet.py` (`action_his_drop`, `_his_hours_taught_default`)
- Modify: `his_hr_academic/models/his_acad_need.py` (`_his_check_covered` counts open lines only, plus `_his_check_uncovered`)
- Create: `his_hr_academic/wizards/his_acad_drop_wizard.py` (model `his.acad.drop.wizard`: `line_id`, `reason` Text required, `hours_taught` Float, default from the line), registered in `wizards/__init__.py`
- Create: `his_hr_academic/views/his_acad_drop_wizard_views.xml`. Add the Drop button and the drop columns to the line list in `views/his_acad_sheet_views.xml`. In `views/his_acad_contract_views.xml`, show the drop state on the contract's lines. Add the access rows to `security/ir.model.access.csv` (hr and pedagogy) and the files to the manifest.
- Modify: `his_hr_academic/data/his_acad_contract_mail.xml` (template `mail_template_acad_module_dropped`, on `his.acad.sheet.line`, in the teacher's language: "<module> is no longer part of your teaching this semester.")

**Interfaces:**
- Consumes: `OPEN_STATES`, `_his_refresh_documents()`, the line fields.
- Produces: `his.acad.sheet.line.action_his_drop(reason: str, hours_taught: float) -> True`, `_his_hours_taught_default() -> float`, `his.acad.need._his_check_uncovered()`.

- [ ] **Step 1: Write the failing tests:**
  - `test_programme_head_drops_a_module`: the `pedagogy` user drops line A with 6 h and a reason → `drop_state == "dropped"`, `dropped_by_id` is that user, a step is logged on the contract, the teacher's mail is queued, and the printed contract is regenerated when it was `generated`.
  - `test_drop_needs_a_reason_and_sane_hours`: an empty reason, negative hours, or hours above `planned_hours` → `UserError`.
  - `test_line_is_dropped_once` (Review Focus 2): a second drop raises `UserError`.
  - `test_drop_refused_once_with_the_director`: a contract at `signing` or `signed` → `UserError`. An FLP line → `UserError`. A plain user → `AccessError`.
  - `test_cannot_drop_ones_own_line`: the `hr` user whose partner is the teacher's partner → `UserError`.
  - `test_hours_taught_default`: no Registrar row gives 0. With progress 0.5 on 18 h, 1 absence and the company's absence hours 1.5, it gives 7.5. Progress 1.2 is capped at 1.
  - `test_drop_reopens_the_need`: a covered need whose module is dropped goes back to `validated`, and a step "Need reopened" is logged.
  - `test_contract_with_no_taught_line_stays_cancellable` (Review Focus 4): every line dropped with 0 h → `print_line_ids` is empty, the contract is still `documents`, and `action_cancel(reason=...)` works.
- [ ] **Step 2: Run them and check they fail.**
- [ ] **Step 3: Implement `action_his_drop`.** It runs these checks, then writes in sudo.
  - Checks: `check_sheet_actor`, the sheet is `accepted`, the source is not `flp` and there is no `flp_key`, there is no `drop_state`, the contract exists and is in `OPEN_STATES`, the reason is not blank, `0 <= hours_taught <= planned_hours`, and the person is not in `own_persons`.
  - Write: lock the row first (`SELECT ... FOR UPDATE` on `his_acad_sheet_line`, then re-read `drop_state`), then write the fields.
  - Then: log on the line and the contract, with `reason = "<code>: <hours> h taught. <reason>"`. Send the mail. Call `sheet.need_id._his_check_uncovered()` and `contract._his_refresh_documents()`.
  - `_his_check_covered` and `_his_check_uncovered` both look at the modules of the accepted sheets' lines with no `drop_state`.
- [ ] **Step 4: Run the module tests (PASS).**
- [ ] **Step 5: Commit** `[ADD] his_hr_academic : Drop button, a module leaves the teacher's semester with its hours taught`.

### Task 6: Change offer, "Replaces", group change, batch guard

**Files:**
- Modify: `his_hr_academic/models/his_acad_sheet.py` (`SOURCES` + `change`, `changes_id`, `replaces_line_id`, `action_change_modules`, checks in `action_submit` / `action_send`, replacement in `_his_answer`, `action_his_change_group`)
- Modify: `his_hr_academic/models/his_acad_batch.py` (`action_send` guard)
- Create: `his_hr_academic/wizards/his_acad_group_wizard.py` (model `his.acad.group.wizard`: `line_id`, `group_id` required) and its view. Add the access rows.
- Modify: `his_hr_academic/views/his_acad_sheet_views.xml` (Change Modules button on accepted non-FLP offers, `changes_id` shown, "Replaces" column on draft change offers with a domain restricted to the teacher's open lines of the semester, Change Group button on lines)

**Interfaces:**
- Consumes: Tasks 1, 3, 5.
- Produces: `his.acad.sheet.action_change_modules() -> dict` (form action of the change offer), `his.acad.sheet.line.action_his_change_group(group) -> True`, `his.acad.sheet._his_check_replacements()`.

- [ ] **Step 1: Write the failing tests:**
  - `test_change_modules_opens_one_change_offer`: on an accepted offer, the `pedagogy` user gets a draft sheet with `source == "change"`, the same person, semester and need, and `changes_id` set. A second click returns the same draft. It is refused on a `draft`, `declined` or FLP sheet.
  - `test_accepted_change_adds_to_the_contract`: the change offer adds module B with no "Replaces". It goes through `_send_offer(..., accept=True)`, and B is on the same contract (no HR-06). It gets its own offer number.
  - `test_accepted_change_replaces_a_line`: a change line for module A with 3 h a week, `replaces_line_id = A`, accepted → old A has `drop_state == "replaced"`, `hours_taught == 0`, and `drop_reason` holds the offer number. The new line is on the contract at the change offer's rate, and `print_line_ids` holds the new line, not the old.
  - `test_declined_change_changes_nothing`: the contract's lines are unchanged.
  - `test_replaces_only_an_open_line_of_the_same_teacher` (Review Focus 3): "Replaces" pointing to another teacher's line, another semester's line, an FLP line or a dropped line → `UserError` at `action_submit` and at `action_send`. A line whose contract is at `signing` → `UserError` at `action_send`.
  - `test_batch_waits_for_a_pending_change_offer` (Review Focus 1): a convened contract in a draft batch, and a change offer for that teacher at `sent` → the batch `action_send` raises `UserError`, and the message holds the teacher name and the offer number. After the answer, it sends.
  - `test_group_change_is_logged`: the `pedagogy` user changes line A's group → `group_id` changed, a step logs the old and new group, and `pdf_id` is unchanged. It is refused once the contract is at `signing`, and on one's own line.
- [ ] **Step 2: Run them and check they fail.**
- [ ] **Step 3: Implement.**
  - `action_change_modules`: `check_sheet_actor`, accepted, source not `flp`. It reuses a draft, priced or sent change offer for the same person and semester, or creates one in sudo (`source="change"`, `changes_id`, `need_id`, `applicant_id`, `semester_id`, `person_id`).
  - `_his_check_replacements()` runs in `action_submit` and in `action_send` for each line with `replaces_line_id`. The replaced line must have the same person and semester, an accepted sheet, no `drop_state`, no `flp_key`, and a contract in `OPEN_STATES`.
  - In `_his_answer(accepted=True)`, before `_his_from_lines`, write the replaced lines in sudo: `drop_state="replaced"`, `hours_taught=0`, `drop_reason=f"Replaced by offer {offer_number}"`, `dropped_on=today`. Then refresh the documents of their contracts. `_his_from_lines` refreshes the receiving contract.
  - Batch guard: for a contracts batch, search sheets with `source="change"`, `state in ("draft", "priced", "sent")`, and the same person and semester as each contract. Raise the message "%(teacher)s has a change offer not answered yet (%(offer)s): wait for the answer or take the contract out of the batch." (with the sheet name when there is no offer number yet).
  - `action_his_change_group`: `check_sheet_actor`, the line has no `drop_state`, the contract is in `OPEN_STATES`, not one's own line. Write in sudo and log "Group changed" `old -> new`.
- [ ] **Step 4: Run the module tests (PASS).**
- [ ] **Step 5: Commit** `[ADD] his_hr_academic : change offers add or replace a teacher's modules; group change; the signing batch waits for open changes`.

### Task 7: Translations, HANDOFF, full CI, PR, merge, staging

**Files:**
- Modify: `his_hr_academic/i18n/fr.po`, `ar.po` (every new msgid, with its `#:` reference)
- Modify: `docs/HANDOFF.md` (Last updated entry and the academic section: the new contract order, change offers, drop, group change; and the line "#133 merged, on staging" that was still missing)

- [ ] **Step 1:** Export the terms with the existing i18n script (`IMG=his-odoo:py3o`). Back up both `.po` files first, and diff them against main for removed msgids ("Apply for a Job" trap). Translate the new terms into fr and ar. The ar wording is plain and a native speaker reviews it later.
- [ ] **Step 2:** Run `test_new_labels_translated` (or the module's i18n test) → PASS.
- [ ] **Step 3:** Lint (`lint.sh`, ruff format included), then a full CI replay on a snapshot worktree. Expected: 0 failures, 0 `odoo.schema` errors.
- [ ] **Step 4:** One independent review of the whole branch (a fresh reviewer on the most capable model). Fix every Critical or Important finding test-first.
- [ ] **Step 5:** Push, open the PR, wait for green CI, merge. That auto-deploys staging with `-u`.
- [ ] **Step 6:** Staging: check the restart log (0 ERROR, migration 19.0.1.5.0 ran, health 200). Run a rolled-back smoke in `odoo shell` covering: drop, change offer with Replaces accepted, contract regenerated, batch guard, pay collect of a dropped line. Report the counts, with nothing left behind.
- [ ] **Step 7:** Update the memory notes (academic RESUME block) and sync HIS-MEMORY.
