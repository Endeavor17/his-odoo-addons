# HR Wave 1, PR 2: hiring to contract signature, induction, follow-ups

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The rest of `his_hr_lifecycle`. HR enters a direct hire, the new hire uploads documents and a photo through a personal link, HR checks the file, the contract is signed by acknowledgement or paper scan, and the signature creates the employee and sends every onboarding task at once. Then come the day-one asset handover, enrolment in an induction cohort (Event) and the 1, 3 and 6-month follow-up surveys.

**Architecture:** One new record, `his.hr.hiring`, holds the person and the contract terms until signature, because in Odoo 19 an `hr.version` needs an employee and creating an employee issues a matricule. The contract acknowledgement's `_his_on_acknowledged` is the single trigger (spec p.2 Δ6). It creates or rehires the employee on the existing `his.person`, then runs the fan-out inside a savepoint so a failure never loses the signature. Cohorts are `event.event` records of type "Induction". Event's own mail scheduler sends the welcome and the J-1 reminder; our daily job only does what Event cannot do. PR 3 (recruitment) will create hirings from accepted offers through `his.hr.hiring._his_create_from_vals(vals)`; no other entry point is needed.

**Tech Stack:** Odoo 19 Community (`odoo:19.0@sha256:dd9013e669caaa23d26765dc55814655eaeecca7cfc2c265dbabae913bce22fd`), Python, QWeb (backend views, PDF reports, one public upload page), `event`, `hr_skills_event`, `calendar`, `survey`, `stock`.

**Spec:** `docs/superpowers/specs/2026-11-29-hr-wave1-design.md`, sections 6.2 (roles HR Training and Attendance Officer, employee file "on the applicant before the employee exists"), 6.3 "Hiring to contract signature", "Induction cohorts" and "Follow-ups", 6.5, and step 2 of section 7. PR 1 plan: `docs/superpowers/plans/2026-11-29-hr-wave1-pr1-core-and-departure.md` (its interfaces are used as they are).

## Global Constraints

- Branch `feature/hr-wave1-pr2` in worktree `.worktrees/hr-wave1-pr2`, cut from `feature/hr-wave1-pr1`. **Do not open the PR until PR #92 is merged.** Then rebase onto `origin/main` and open it against `main` (never stacked).
- Versions: `his_hr_dossier` 19.0.1.1.0, `his_hr_lifecycle` 19.0.1.1.0 (no migration script: neither is installed anywhere yet).
- `his_hr_lifecycle` gains the dependencies `event`, `hr_skills_event` and `calendar` (`stock` comes through `his_patrimoine`). Still no `campus_*`, `insite_*` or `hr_recruitment` dependency.
- All PR 1 constraints still apply: English source strings with `i18n/fr.po` (including model names of every new `_inherit`: `his.hr.document`, `event.event`, `event.registration`, `event.type`); French unaccented-ASCII code comments; no ACL on `base.group_user` for `his_` models; `groups="hr.group_hr_user"` or stricter on every new `hr.employee` field absent from `hr.employee.public`; scheduled jobs that read `hr.version` contract dates run `sudo()`.
- New `ir.config_parameter` entries, `noupdate="1"`, in `his_hr_dossier/data/his_hr_params.xml`, shown in the HR Files settings block:
  `his_hr.hiring_reminder_days` 3, `his_hr.hiring_escalation_days` 6, `his_hr.upload_max_mb` 10, `his_hr.medical_visit_days` 30 (labelled "to confirm by legal"), `his_hr.cohort_list_days` 10, `his_hr.cohort_objection_days` 5, `his_hr.cohort_welcome_days` 7, `his_hr.followup_months` `1,3,6`.
- Uploads accept only `application/pdf`, `image/jpeg` and `image/png`, detected with `odoo.tools.mimetypes.guess_mimetype` on the bytes (never the browser's claim), and no file above `his_hr.upload_max_mb`.
- Letter and survey wording are placeholders filled from the record. `noupdate="1"` on surveys, event type and mail templates, so HR's edits survive upgrades.
- Commits by Endeavor, NO `Co-Authored-By` trailer. Messages: `[IMP] his_hr_dossier : ...`, `[IMP] his_hr_lifecycle : ...`, `[IMP] his_role_catalogue : ...`.
- Docker is a snap: never mount or write under `/tmp`, pipe output through `| cat`.

**Test command:** the PR 1 command, with two changes. The base install line gains `event,hr_skills_event,calendar`:

```bash
$RUN odoo $DB $ADD -d hr_base --without-demo=True --stop-after-init -i his_hr_base,his_access_base,his_patrimoine,his_role_catalogue,survey,hr_skills,event,hr_skills_event,calendar | cat
```

and the run uses `-i his_hr_dossier,his_hr_lifecycle -u his_role_catalogue,his_access_base,his_hr_base` with `--test-tags /his_hr_dossier,/his_hr_lifecycle,/his_role_catalogue,/his_access_base,/his_hr_base`. Pass means the last line reads `0 failed, 0 error(s) of N tests` with N above PR 1's count. Mohamed prefers few runs: write a whole task, then run it once.

## Review Focus

1. **A direct hire who is already in the register** (former employee, student, admission applicant): the same `his.person` is reused, an existing matricule is kept, `type_personne` changes only from `candidat`, and a former employee is rehired on their archived `hr.employee` with a new version. A person who already has an **active** employee is refused. → Task 2 and Task 3 tests.
2. **Setup failing after signature** (for example a contract type or job that was archived in the meantime): the signature is kept and the hiring shows the error. HR Administration gets a task. "Retry Setup" is idempotent: it never creates a second employee, CNAS file or registration. → Task 3 test.
3. **The upload page under bad input:** a wrong file type disguised by its extension, a file over the limit, an expired or unknown token, an upload onto an already accepted document, or a second photo. Each gets a clear message on the page, never a server error, and the stored data stays unchanged. → Task 2 tests.
4. **No induction cohort after the start date, or the next cohort is full:** HR Training gets a task, and the daily job enrols the hire as soon as a cohort with free seats exists. The hire is never enrolled twice. → Task 5 test.
5. **No manager, or a manager without a user:** manager tasks and the manager follow-up survey go to the HR Manager, as in PR 1. → Task 3 and Task 6 tests.

---

### Task 1: Core additions (two roles, documents without an employee yet, acknowledgement signer)

**Files:**
- Modify: `his_hr_dossier/security/his_hr_dossier_security.xml`, `models/res_company.py`, `models/res_config_settings.py`, `views/res_config_settings_views.xml`, `views/menus.xml` (menu visibility), `data/his_hr_params.xml`, `models/his_hr_document.py`, `models/his_hr_document_type.py`, `models/hr_employee.py`, `models/his_hr_acknowledgement.py`, `controllers/acknowledgement.py`, `views/acknowledgement_templates.xml`, `__manifest__.py`, `i18n/fr.po`, `tests/common.py`, `tests/test_roles.py`, `tests/test_acknowledgement.py`, `tests/test_documents.py`
- Modify: `his_role_catalogue/data/his_hr_roles.xml` (two roles, `forcecreate="0"`), `his_role_catalogue/i18n/fr.po`, `his_role_catalogue/tests/test_catalogue.py`

**Interfaces:**
- Groups: `his_hr_dossier.group_hr_training` "HR Training" (implies `hr.group_hr_user`), `his_hr_dossier.group_hr_attendance` "Attendance Officer" (implies `base.group_user` only). `group_hr_head` additionally implies `group_hr_training`. Catalogue roles `role_hr_training` and `role_attendance_officer`.
- `res.company`: `his_hr_training_user_id`, `his_hr_attendance_user_id`; `_his_hr_user(role)` accepts `"training"` and `"attendance"`; `res.company.his_hr_announcement_channel_id` (Many2one `discuss.channel`, "Newcomer Announcements", optional). All three are in Settings.
- `his.hr.document.type._his_required(stage: str, contract_type) -> his.hr.document.type`: the types of that stage whose `contract_type_ids` is empty or contains `contract_type`. `hr.employee._his_missing_document_types` is rewritten on top of it, with no behaviour change.
- `his.hr.document.employee_id` becomes `required=False`. Lifecycle (Task 2) adds the second owner and the "one of the two" constraint.
- `his.hr.acknowledgement`: `employee_id` becomes `required=False`. New stored `signer_name` (Char, required) and `signer_email` (Char). `_his_request(record, name, report_xmlid, employee=None, signer_name=None, signer_email=None)` defaults them to `employee.name` and `employee.private_email or employee.work_email`. `recipient_email` reads `signer_email`. `_his_sign` compares the typed name with `signer_name`. The page shows the first word of `signer_name`. Existing PR 1 calls keep working unchanged.
- `tests/common.py`: `cls.training_user` and `cls.attendance_user`, each with an employee, set as company holders.

- [ ] **Step 1: Write the failing tests**
  - `test_roles.py`:
    - `test_head_holds_training`
    - `test_attendance_officer_is_not_hr` (`has_group("hr.group_hr_user")` is False)
    - `test_role_holder_fallback_training`
    - `test_catalogue_roles_grant_their_group` extended to the two new roles.
  - `test_acknowledgement.py`:
    - `test_request_without_employee_uses_signer` (no employee; the mail goes to `signer_email`; signing with `signer_name` works and signing with another name is refused)
    - `test_request_with_employee_unchanged` (`signer_name == employee.name`).
  - `test_documents.py`: `test_required_types_helper` (same cases as `test_missing_types_follow_contract_type`, called on the helper).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** The two new groups are also added to the "HR Files" root menu's `groups`.
- [ ] **Step 4: Run.** Expected: PASS, PR 1 tests included.
- [ ] **Step 5: Commit** `[IMP] his_hr_dossier : roles Formation et Pointage, signataire d'une decharge sans salarie`.

---

### Task 2: Hiring record, identity match, upload page

**Files:**
- Create: `his_hr_lifecycle/models/his_hr_hiring.py`, `models/his_hr_document.py` (`_inherit`), `controllers/__init__.py`, `controllers/hiring_upload.py`, `views/his_hr_hiring_views.xml`, `views/hiring_upload_templates.xml`, `data/hiring_mail_templates.xml`, `tests/common.py` (`HisHiringCase`), `tests/test_hiring.py`, `tests/test_hiring_upload.py`
- Modify: `his_hr_lifecycle/__init__.py`, `models/__init__.py`, `security/*`, `data/his_hr_lifecycle_cron.xml`, `__manifest__.py`, `tests/__init__.py`, `i18n/fr.po` (menu "HR Files > Hirings" goes in `views/his_hr_hiring_views.xml`, next to how the departure views declare theirs)
- `data/hiring_mail_templates.xml` holds four templates: `mail_template_hiring_upload` (link), `mail_template_hiring_reminder`, `mail_template_hiring_rejected` (reason + link), `mail_template_hiring_medical` (Task 3). Each sets `use_default_to` False (PR 1 trap: otherwise `email_to` is ignored).

**Interfaces:**
- `his.hr.hiring` (`mail.thread`, `mail.activity.mixin`):
  - Person: `name` (required), `private_email` (required), `phone`, `image_1920` (Image, the badge photo), `person_id` (`his.person`, `groups="hr.group_hr_user"`), `suggested_person_id` (readonly), `confirmed_new` (Boolean).
  - Terms (p.2 Δ6): `job_id` (required), `department_id`, `manager_id` (`hr.employee`, the future `parent_id`), `contract_type_id` (required), `start_date` (required), `contract_end_date` (required when the contract type is `his_hr_base.contract_type_dz_cdd`), `trial_end_date`, `wage` (Monetary, `groups="his_hr_dossier.group_hr_admin,his_hr_dossier.group_hr_payroll"`), `resource_calendar_id`, `cnas_eligible` (Boolean).
  - Process: `state` (Selection `draft|collecting|checking|contract|signed|done|cancelled`), `document_ids` (One2many on the new `his.hr.document.hiring_id`), `missing_count` (computed), `token` (`groups="base.group_system"`), `upload_url` (computed, `groups="base.group_system"`), `token_expires_on`, `last_reminder_on`, `escalated` (Boolean), `contract_ack_id`, `employee_id` (readonly), `setup_error` (Text, readonly).
- `his.hr.document.hiring_id` (`ondelete="cascade"`, index). Constraint: at least one of `employee_id` and `hiring_id` is set (`hiring_id` stays after the move to the employee, as provenance). Unique (`hiring_id`, `type_id`). Rule for HR groups: unchanged (confidentiality). Team Manager rule: unchanged, so a hiring's documents are never visible to managers.
- `hiring._his_missing_document_types() -> his.hr.document.type`: `_his_required("hiring", contract_type_id)` minus the types of accepted documents.
- `hiring.action_start()` (`group_hr_admin`, `draft` → `collecting`):
  1. When there is no `person_id`, call `his.person._find_or_flag_match({"name", "email": private_email, "phone"}, types=None)` in sudo. On a match with `confirmed_new` False, set `suggested_person_id` and raise a `UserError` that names the person and its matricule. The button "Use Suggested Person" copies it into `person_id`. With no match, or with `confirmed_new`, create `his.person` in sudo with `type_personne="candidat"`, `source_system="odoo_hr"`, `match_method="new"`, `email_personnel=private_email`, `phone`, which issues no matricule.
  2. Refuse when `person_id` already has an active `hr.employee`.
  3. Create one `missing` document per missing type. Set the token (`secrets.token_urlsafe(32)`) and `token_expires_on = today + his_hr.ack_expiry_days`, then email `mail_template_hiring_upload` with `upload_url`.
- `hiring.action_resend_link()`: new token and new expiry, then email again.
- `his.hr.hiring._his_create_from_vals(vals: dict) -> his.hr.hiring`: creates in sudo and runs `action_start()`. This is the entry point PR 3 will call.
- Daily `_cron_hiring_followup(today=None)` on `collecting`: when `last_reminder_on` (or the day the link was sent) plus `his_hr.hiring_reminder_days` has come and documents are still missing or rejected, email the reminder again. Once the link is `his_hr.hiring_escalation_days` old with documents missing and `escalated` False, schedule one activity for `_his_hr_user("admin")` and set `escalated`.
- When every required document is `uploaded` or `accepted`, `collecting` moves to `checking` and HR Administration gets an activity "Check the file of <name>" (p.2 Δ5).
- Routes (`auth="public"`, CSRF on):
  - `GET /his/hr/hiring/<token>`: the first name, then one row per document still to send (missing or rejected, with the rejection reason) and the photo when it is empty.
  - `POST /his/hr/hiring/<token>`: multipart, fields `doc_<id>` and `photo`.
  - Unknown token, expired token or a state other than `collecting`/`checking`: the "link not valid" page, with HTTP 404 for unknown tokens.
  - Each file is checked on its own and a refused file does not discard the others. The page lists what was received and what was refused, and why (type or size).
  - Uploading onto an `accepted` document is ignored. The photo is kept once set, unless HR clears it.

- [ ] **Step 1: Write the failing tests**
  - `test_hiring.py` (`HisHiringCase` extends `HisHrCase` with two document types for the hiring stage, one CDD-only and one PDF for every contract):
    - `test_start_creates_candidate_without_matricule` (person `type_personne == "candidat"`, `matricule_institutionnel` empty)
    - `test_start_suggests_existing_person` (Review Focus 1: same email as an existing person gives a `UserError` and `suggested_person_id` set)
    - `test_confirmed_new_creates_person`
    - `test_active_employee_is_refused` (Review Focus 1: `person_id = self.employee.person_id`)
    - `test_start_creates_missing_documents` (two for a CDD, one for a CDI)
    - `test_reminder_and_escalation_periods` (day 3: one email; day 5: nothing; day 6: one admin activity; day 9: email, no second activity)
    - `test_all_uploaded_moves_to_checking`
    - `test_talent_reads_no_wage` (reading `wage` as a Talent Acquisition user raises `AccessError`).
  - `test_hiring_upload.py` (`HttpCase`):
    - `test_page_lists_missing`
    - `test_upload_pdf_marks_uploaded`
    - `test_disguised_file_refused` (PNG magic bytes are fine, but an `.exe` renamed `.pdf` is refused and the document stays `missing`)
    - `test_oversize_refused` (`his_hr.upload_max_mb = 1`, 2 MB of bytes)
    - `test_expired_and_unknown_token` (404 for an unknown token, a clear page for an expired one)
    - `test_accepted_document_not_overwritten`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Hiring form: a status bar, the terms, the documents with Accept and Reject. Reject opens a small wizard for the reason (`his.hr.document.reject.wizard`, `reason` required), which calls `action_reject(reason)` and emails the new hire the reason and the link.
  - Kanban by state.
  - The page reuses the acknowledgement page's layout and CSS variables.
  - Rules on `his.hr.hiring`:
    - `group_hr_admin` all;
    - other `hr.group_hr_user` read;
    - `group_hr_team_manager` read where `manager_id child_of user.employee_ids`;
    - `group_hr_it` and `group_hr_attendance` read where `state in (signed, done)`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[IMP] his_hr_lifecycle : embauche directe, pieces et photo par lien personnel`.

---

### Task 3: Contract, signature and fan-out

**Files:**
- Create: `his_hr_lifecycle/report/hiring_reports.xml` (employment contract, personnel register extract), `tests/test_hiring_signature.py`
- Modify: `models/his_hr_hiring.py`, `views/his_hr_hiring_views.xml`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- Consumes: `his.hr.acknowledgement._his_request(..., signer_name=, signer_email=)` (Task 1), `his.hr.cnas.reduction._his_open_for` (PR 1), `his.hr.deadline._his_sync` (PR 1), `hiring._his_enrol_next_cohort()` (Task 5; until then a method that returns nothing), `res.company._his_hr_user`.
- `hiring.action_send_contract()` (`group_hr_admin`, `checking` → `contract`): refused while any required document is not `accepted`. Calls `_his_request(hiring, "Employment Contract - <name>", "his_hr_lifecycle.report_employment_contract", signer_name=name, signer_email=private_email)`. The paper fallback is the acknowledgement's own `action_mark_paper`.
- `hiring._his_on_acknowledged(ack)` when `ack == contract_ack_id`: state `signed`, then `_his_setup()` in `with self.env.cr.savepoint()`. On an exception, write `setup_error` (the message), schedule an activity for `_his_hr_user("admin")` "Setup after signature failed", and log it. Never re-raise: the signature page must answer.
- `hiring.action_retry_setup()` (`group_hr_admin`, only `signed` with `setup_error`): clears the error and runs `_his_setup()` again, raising this time.
- `hiring._his_setup()`, idempotent at every step:
  1. **Person:** `type_personne` set to `"employe"` only if it is `"candidat"`. Then `person_id._his_attribuer_matricule(sequence_date=start_date)`, which keeps an existing number.
  2. **Employee:** reuse `employee_id` if set. Otherwise, when the person has an archived `hr.employee`, unarchive it and call `create_version({...terms, "date_version": start_date})`. Otherwise create `hr.employee` with `person_id`, `work_contact_id = person.partner_id`, `name`, `private_email`, `image_1920`, `job_id`, `department_id`, `parent_id = manager_id`, and the terms (`contract_type_id`, `contract_date_start = start_date`, `contract_date_end`, `trial_date_end`, `wage`, `resource_calendar_id`). Write `employee_id`.
  3. **Documents and acknowledgement:** `document_ids.employee_id` and `contract_ack_id.employee_id` set to the employee.
  4. **Medical visit:** `_his_sync(hiring, "medical_visit", start_date + his_hr.medical_visit_days, employee)`, plus one email (`mail_template_hiring_medical`) to the new hire, the manager's user and `_his_hr_user("attendance")` (p.2 Δ9).
  5. **Activities**, each scheduled only once by summary on the hiring:
     - IT (`_his_hr_user("it")`): "Badge, accounts and equipment for <name>", due `start_date`. The photo and job are on the record.
     - Manager (`manager_id.user_id` if active, else `_his_hr_user("head")`): "Prepare the welcome, the 30-60-90 day plan and a buddy", due `start_date`.
     - Attendance (`_his_hr_user("attendance")`): "Set the working schedule", due `start_date`.
     - Payroll (`_his_hr_user("payroll")`): "Create in PC Paie and declare CNAS affiliation", due `start_date`.
  6. **CNAS:** when `cnas_eligible`, `_his_open_for(employee, start_date)`.
  7. **Induction:** `_his_enrol_next_cohort()`.
- `hr.employee` gets a print action, "Personnel Register" (Adm. 4), on the list view for `group_hr_admin`: matricule, name, job, department, contract type, start date, end date. Reading the dates needs sudo inside the report.

- [ ] **Step 1: Write the failing tests** in `test_hiring_signature.py`:
  - `test_contract_needs_every_document_accepted`
  - `test_signature_creates_employee_with_matricule` (`employee.person_id == hiring.person_id`, matricule set, `contract_date_start == start_date`, one `his.person` for that email, `work_contact_id == person.partner_id`)
  - `test_paper_scan_also_triggers_setup`
  - `test_documents_and_ack_move_to_employee`
  - `test_fan_out_tasks` (activities for IT, manager, attendance and payroll; medical-visit deadline at start + 30)
  - `test_no_manager_goes_to_head` (Review Focus 5)
  - `test_cnas_file_only_when_eligible`
  - `test_existing_matricule_kept` (Review Focus 1)
  - `test_rehire_reuses_archived_employee` (Review Focus 1: same `hr.employee` id, now active, a new version starting at `start_date`)
  - `test_setup_failure_keeps_signature` (Review Focus 2: archive the job before signing; ack `signed`, hiring `signed` with `setup_error`, no employee, one admin activity)
  - `test_retry_setup_is_idempotent` (Review Focus 2: run `_his_setup()` twice after fixing the job; one employee, one CNAS file, one set of activities)
  - `test_personnel_register_renders` (`_render_qweb_pdf` returns bytes).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** On the hiring form: "Send Contract", the acknowledgement as a smart button, the employee as a smart button once it exists, and "Retry Setup" when there is an error.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[IMP] his_hr_lifecycle : contrat signe, creation du salarie et taches d'arrivee`.

---

### Task 4: Day-one asset handover

**Files:**
- Create: `his_hr_lifecycle/models/his_hr_asset_line.py`, `report/asset_handover_report.xml`, `tests/test_asset_handover.py`
- Modify: `models/his_hr_hiring.py`, `models/his_hr_departure.py` (`action_register`), `models/hr_employee.py` (the "Assets held" smart button also counts free lines), `views/*`, `security/*`, `i18n/fr.po`

**Interfaces:**
- `his.hr.asset.line`: `employee_id` (required), `hiring_id`, `lot_id` (`stock.lot`, optional), `name` (required; defaults to the lot's product name), `handed_on` (Date), `returned_on` (Date), `ack_id`. Rights: HR groups and `group_hr_it` read and write; Team Manager reads its team's.
- `hiring.asset_line_ids` are entered by HR or IT on a `signed` hiring that has an employee.
- `hiring.action_hand_over()` (`group_hr_admin` or `group_hr_it`): sets `handed_on = today` on every line and `lot_id.his_holder_employee_id = employee` (sudo). Refused when a lot is already held by another active employee. Then `_his_request(hiring, "Asset Handover - <name>", "his_hr_lifecycle.report_asset_handover", employee)`.
- `_his_on_acknowledged(ack)` for that acknowledgement: state `done` (p.2 Δ13).
- PR 1 `departure.action_register()` also adds one `asset` departure line per `his.hr.asset.line` of the employee with no `lot_id` and no `returned_on`. Lot lines are still built from `his_holder_employee_id`, so a lot is never listed twice. New field `his.hr.departure.line.asset_line_id`. Ticking such a line done sets that asset line's `returned_on`.

- [ ] **Step 1: Write the failing tests** in `test_asset_handover.py`:
  - `test_hand_over_sets_lot_holder_and_requests_ack`
  - `test_lot_held_by_other_is_refused`
  - `test_ack_closes_hiring`
  - `test_departure_lists_lot_once_and_free_items` (one lot and one free line give two asset lines)
  - `test_returning_free_item_dates_it`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS, PR 1 departure tests included.
- [ ] **Step 5: Commit** `[IMP] his_hr_lifecycle : remise du materiel le premier jour, reprise au depart`.

---

### Task 5: Induction cohorts

**Files:**
- Create: `his_hr_lifecycle/models/event_event.py`, `models/event_registration.py`, `data/induction_data.xml` (event type, two event mail templates, welcome card template), `views/event_views.xml`, `tests/test_induction.py`
- Modify: `models/his_hr_hiring.py` (`_his_enrol_next_cohort`), `data/his_hr_lifecycle_cron.xml`, `security/*` (`group_hr_training` implies `event.group_event_user`; `group_hr_head` implies `event.group_event_manager`), `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- Data: `event_type_induction` "Induction" (`noupdate="1"`), with `event_type_mail_ids`: `mail_template_induction_welcome` at 7 days `before_event` (the welcome card) and Event's own reminder at 1 day `before_event`. Both are editable by HR. The 7 matches `his_hr.cohort_welcome_days` at install; the README says to change both together.
- `event.event` (an `_inherit`, fields shown only on Induction events):
  - `his_is_induction` (computed stored: `event_type_id == event_type_induction`)
  - `his_speaker_ids` (Many2many `res.partner`)
  - `his_kit_product_id` (`product.product`, storable)
  - `his_list_sent` (Boolean), `his_invites_sent` (Boolean), `his_calendar_event_id`.
- `event.registration` (an `_inherit`): `his_hiring_id`, `his_employee_id` (`groups="hr.group_hr_user"`), `his_kit_move_id` (`stock.move`).
- `hiring._his_enrol_next_cohort()`:
  - Skip when the hiring has an open registration on an Induction event.
  - Otherwise pick the Induction event with the smallest `date_begin >= start_date` whose `seats_available > 0` or `seats_limited` False.
  - Register `employee.work_contact_id` with `his_hiring_id` and `his_employee_id`.
  - With no such event, schedule one activity for `_his_hr_user("training")`, "No induction cohort with free seats after <start_date>".
- Daily `_cron_induction(today=None)` (on `his.hr.hiring` and `event.event`):
  1. Retry `_his_enrol_next_cohort()` for every `signed`/`done` hiring with no registration.
  2. For every Induction event whose start is `his_hr.cohort_list_days` away or nearer, with `his_list_sent` False: one activity for `_his_hr_user("head")` listing the participants, "Object before <date_begin - cohort_objection_days>" (p.3 Δ5, inform and object; objecting means cancelling the registration), then `his_list_sent = True`.
  3. For events whose start is `his_hr.cohort_welcome_days` away or nearer, with `his_invites_sent` False:
     - a `calendar.event` with the cohort's dates, location `address_id`, and attendees = participants' managers' partners + `his_speaker_ids` (p.3 Δ6, accept or decline natively);
     - one post in `company.his_hr_announcement_channel_id` (skipped when empty) with each newcomer's name, job and photo as attachments (p.3 Δ4);
     - then `his_invites_sent = True`.
- `event.registration.action_set_done()` override, for Induction registrations with an employee:
  - Create an `hr.resume.line` (`line_type_id = hr_skills.resume_type_training`, `course_type = "onsite"`, `event_id`, `name` = event name, `date_start` = event date), unless one exists for that event and employee.
  - When `his_kit_product_id` is set and `his_kit_move_id` is empty, create and validate a `stock.move` of 1 unit from the company warehouse's `lot_stock_id` to `stock.stock_location_inventory`, and keep it on `his_kit_move_id`.
  - The minimum stock rule that triggers purchase is configuration (an orderpoint on the kit product), documented in the README, not code.

- [ ] **Step 1: Write the failing tests** in `test_induction.py`:
  - `test_signature_enrols_next_cohort` (two events, the nearer one after `start_date` is chosen)
  - `test_full_cohort_skipped`
  - `test_no_cohort_tells_training_then_enrols_later` (Review Focus 4: activity first; after creating an event, the cron registers once and a second cron run creates no second registration)
  - `test_list_to_head_once` (J-10: one activity; a rerun adds none)
  - `test_invitations_and_announcement_once` (J-7: one `calendar.event` with the manager's and speakers' partners; one channel message with the photo attachment; a rerun adds nothing)
  - `test_attendance_adds_resume_line_and_consumes_kit` (resume line with `event_id`; kit `qty_available` down by 1; `action_set_done` twice gives one line and one move).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Menu "HR Files > Induction Cohorts" (Induction events only, `group_hr_training`). Event form additions are in an "Induction" page visible when `his_is_induction`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[IMP] his_hr_lifecycle : sessions d'integration, inscription automatique, kits et parcours`.

---

### Task 6: Follow-up surveys at 1, 3 and 6 months

**Files:**
- Create: `his_hr_lifecycle/models/his_hr_followup.py`, `data/survey_followup.xml` (two surveys: recruit, manager), `views/his_hr_followup_views.xml`, `tests/test_followup.py`
- Modify: `models/his_hr_hiring.py` (smart button), `data/his_hr_lifecycle_cron.xml`, `security/*`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `his.hr.followup`: `hiring_id` (required), `employee_id` (related, stored), `months` (Integer), `respondent` (Selection `recruit|manager`), `survey_input_id`, `sent_on`. Unique (`hiring_id`, `months`, `respondent`). Readable by `group_hr_talent` and `group_hr_head` only. Both surveys keep no `restrict_user_ids`, so Talent Acquisition reads the answers through the core survey rule (spec 6.3: "visible to Talent Acquisition and the HR manager").
- Daily `_cron_followups(today=None)`: for each `signed`/`done` hiring with an active employee, and each `m` in `his_hr.followup_months` (comma list), once `start_date + relativedelta(months=m) <= today` and the pair has no follow-up yet:
  - **recruit:** `survey_followup_recruit._create_answer(email=employee private or work email)`, emailed with `get_start_url()`;
  - **manager:** `survey_followup_manager._create_answer(user=manager user, falling back to _his_hr_user("head"))` plus an activity for that user.
  - A missing email is logged as a note on the hiring, and the next run tries again.
  - Late starts are caught up: a hire already three months in gets only the follow-ups due, each once.

- [ ] **Step 1: Write the failing tests** in `test_followup.py`:
  - `test_one_month_sends_both` (two follow-ups, two `survey.user_input`)
  - `test_rerun_sends_nothing_new`
  - `test_late_start_catches_up_once` (start four months ago: 1 and 3 sent, 6 not)
  - `test_manager_missing_goes_to_head` (Review Focus 5)
  - `test_talent_reads_answers_officer_does_not` (a plain `hr.group_hr_user` gets `AccessError` on `his.hr.followup`)
  - `test_departed_employee_gets_none` (archived employee: nothing sent).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Placeholder questions: overall feeling (1-5), what helped, what was missing; for the manager, integration (1-5) and comments.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[IMP] his_hr_lifecycle : questionnaires de suivi a 1, 3 et 6 mois`.

---

### Task 7: Translations, full CI replay, local click-through, PR

**Files:**
- Modify: the three `i18n/fr.po` files, both `README.md` (hiring flow, cohort setup, kit orderpoint, the cohort-welcome setting that must match the event type's mail delay)

- [ ] **Step 1: Export** each module's terms from `hr_run` (`--entrypoint odoo`, `-o /mnt/ws/x.pot`). Every `msgid` has a French `msgstr`, including the model names of `his.hr.document`, `event.event`, `event.registration` and `event.type`.
- [ ] **Step 2: Lint:** `ruff check .`, `ruff format --check .`, `pylint --rcfile=.pylintrc` on `MODULES`, `python tools/verifier_polices.py`.
- [ ] **Step 3: Replay the CI test job** on a fresh database (full `MODULES`; `ci.yml` installs the new dependencies `event`, `hr_skills_event` and `calendar` through the manifest). Expected: `0 failed, 0 error(s)`, and no test count drop on other modules versus `origin/main`.
- [ ] **Step 4: Click through locally** as HR Administration, Team Manager, IT, HR Training and Attendance Officer:
  - a direct hire, from creation to the upload link on a phone-width window;
  - a rejection with its reason;
  - the contract signed by link;
  - the employee created with a matricule and the four tasks;
  - the asset handover;
  - the cohort enrolment, list and invitation;
  - attendance with a resume line.

  Screenshot each step and look at the screenshots.
- [ ] **Step 5: Commit** `[I18N] his_hr_dossier, his_hr_lifecycle : traductions francaises (embauche, integration)`. Push the branch. **When #92 is merged:** `git rebase origin/main`, rerun Step 3, open the PR against `main`. After that merge, on staging: `odoo-upgrade -u his_hr_dossier,his_hr_lifecycle,his_role_catalogue`, put the two new roles on `[FICTIF]` positions, set the training and attendance holders, and create one Induction cohort.
