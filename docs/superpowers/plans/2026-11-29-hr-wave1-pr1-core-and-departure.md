# HR Wave 1, PR 1: HR core, contract deadlines, CNAS file, departure

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Two new modules that work on the current employees (staff and teachers): `his_hr_dossier` (HR roles, employee file, single deadline calendar, acknowledgements by personal link) and the first half of `his_hr_lifecycle` (contract-end and probation evaluations, CNAS reduction file, departure).

**Architecture:** `his_hr_dossier` is the core every HR process reuses; it knows nothing about hiring or departure. `his_hr_lifecycle` plugs into it through three hooks: the deadline calendar's `_his_on_alert`, the acknowledgement callback `_his_on_acknowledged`, and the company's HR role holders. Departure ends by running Odoo's own `hr.departure.wizard`, so native fields and user archiving stay Odoo's.

**Tech Stack:** Odoo 19 Community (`odoo:19.0@sha256:dd9013e669caaa23d26765dc55814655eaeecca7cfc2c265dbabae913bce22fd`), Python, QWeb (backend views, PDF reports, one public page), `survey`, `hr_skills`, `his_patrimoine`.

**Spec:** `docs/superpowers/specs/2026-11-29-hr-wave1-design.md` (sections 6.2, 6.3 "Contract deadlines", 6.3 "Departure", 6.5, 7 step 1). PR 2 (hiring, induction) and PR 3 (recruitment) get their own plans.

## Global Constraints

- Modules `his_hr_dossier` and `his_hr_lifecycle`, version `19.0.1.0.0`, license LGPL-3, author "Groupe HIS-HTC-IRA", category "Human Resources". Both added to `MODULES` in `.github/workflows/ci.yml`.
- `his_hr_dossier` depends: `his_hr_base`, `hr`, `mail`, `portal`. `his_hr_lifecycle` depends: `his_hr_dossier`, `survey`, `hr_skills`, `his_patrimoine`. Neither depends on any `campus_*` or `insite_*` module.
- Source strings in ENGLISH, French in `i18n/fr.po` of each module (the `his_access_base` language test checks it, including model names of every new `_inherit`). Code comments in French, unaccented ASCII in Python. One font: no font declarations.
- No ACL line on `base.group_user` for any `his_` model (`his_access_base` `test_aucun_modele_metier_ouvert_a_tout_le_monde`). No role may grant a group in `SENSITIVE_GROUP_XMLIDS`.
- Every field added to `hr.employee` that is not on `hr.employee.public` carries `groups="hr.group_hr_user"` or stricter. The new field on `stock.lot` carries `groups="hr.group_hr_user,stock.group_stock_manager"` (models loaded by the till must stay readable by a plain POS user).
- Contract dates on `hr.version` are `groups="hr.group_hr_manager"`: code that reads them for scheduled jobs runs `sudo()`; the HR Administration group implies `hr.group_hr_manager`.
- Every delay is an `ir.config_parameter` with a default, created `noupdate="1"` in `his_hr_dossier/data/his_hr_params.xml` (values are the TO-BE's):
  `his_hr.deadline_alert_days` 30, `his_hr.deadline_reminder_days` 15, `his_hr.deadline_escalation_days` 7, `his_hr.ack_expiry_days` 30, `his_hr.cnas_filing_days` 10, `his_hr.cnas_reminder_days` 15, `his_hr.cnas_exit_days` 10, `his_hr.asset_reminder_days` 3. Legal ones (`cnas_*`) are labelled "to confirm by legal" in the settings view.
- Commits by the configured git user (Endeavor), NO `Co-Authored-By` trailer. Messages in French: `[ADD] his_hr_dossier : ...`, `[ADD] his_hr_lifecycle : ...`, `[IMP] his_role_catalogue : ...`.
- Docker is a snap: never mount or write under `/tmp`; pipe docker output through `| cat`. Work in a worktree under the repo (`.worktrees/hr-wave1-pr1`).

**Test command** (every task; run from the worktree):

```bash
# once: base with the CI prerequisites (from the main repo: `docker compose up -d db`)
IMG=odoo:19.0@sha256:dd9013e669caaa23d26765dc55814655eaeecca7cfc2c265dbabae913bce22fd
RUN="docker run --rm -i --user root -e PGPASSWORD=odoo --network his-odoo-addons_default -v $PWD:/mnt/ws $IMG"
DB="--db_host=db --db_user=odoo --db_password=odoo"
ADD="--addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/ws"
$RUN odoo $DB $ADD -d hr_base --without-demo=True --stop-after-init -i l10n_dz,point_of_sale,his_person_core,his_academic_base | cat
cat tools/charger_plan_comptable_dz.py | $RUN odoo shell $DB $ADD -d hr_base --no-http --log-level=warn | cat
cat tools/seed_categories.py | $RUN odoo shell $DB $ADD -d hr_base --no-http --log-level=warn | cat
$RUN odoo $DB $ADD -d hr_base --without-demo=True --stop-after-init -i his_hr_base,his_access_base,his_patrimoine,his_role_catalogue,survey,hr_skills | cat
# each run
$RUN bash -c "dropdb -h db -U odoo --if-exists hr_run; createdb -h db -U odoo -T hr_base hr_run"
$RUN odoo $DB $ADD -d hr_run --without-demo=True --stop-after-init \
  -i his_hr_dossier,his_hr_lifecycle -u his_role_catalogue,his_access_base,his_hr_base \
  --test-enable --test-tags /his_hr_dossier,/his_hr_lifecycle,/his_role_catalogue,/his_access_base,/his_hr_base \
  --log-level=test 2>&1 | grep -E "FAIL|ERROR|tests$|Traceback" | cat
```
Pass = last line `0 failed, 0 error(s) of N tests` with N > 0. Until `his_hr_lifecycle` exists (Tasks 1-4), drop it from `-i` and `--test-tags`. Mohamed prefers few runs: write a whole task, then run once.

## Review Focus

1. **Employee with no manager** (`parent_id` empty, or a manager without a user): the evaluation, clearance and every manager activity go to the company's HR Manager user instead of failing. → Task 5 and Task 7 tests.
2. **A contract date changed or cleared after the alert went out:** the deadline moves or is cancelled, no second review is created, and reminders follow the new date. → Task 3 test.
3. **A personal link opened twice, after expiry, or with a wrong token:** one signature only, a clear page, never a server error or a signature on someone else's document. → Task 4 test.
4. **A teacher employee** (`his.person.type_personne == "enseignant"`) goes through review and departure like staff, and no Campus+/InSite model is written. → Task 7 test.
5. **Native departure with odd users:** an employee without a user, or whose user is linked to another active employee, completes the departure; the user is archived only when the native wizard would archive it. → Task 7 test.

---

### Task 1: `his_hr_dossier` skeleton, HR groups, role holders, catalogue roles

**Files:**
- Create: `his_hr_dossier/__init__.py`, `__manifest__.py`, `README.md`, `models/__init__.py`, `models/res_company.py`, `models/res_config_settings.py`, `security/his_hr_dossier_security.xml`, `security/ir.model.access.csv`, `data/his_hr_params.xml`, `views/res_config_settings_views.xml`, `views/menus.xml`, `i18n/fr.po`, `tests/__init__.py`, `tests/common.py`, `tests/test_roles.py`
- Modify: `.github/workflows/ci.yml` (`MODULES`: add `his_hr_dossier,his_hr_lifecycle`), `his_role_catalogue/__manifest__.py` (depend on `his_hr_dossier`), `his_role_catalogue/data/his_role_data.xml` (six roles), `his_role_catalogue/i18n/fr.po`

**Interfaces:**
- Produces groups (xmlids in `his_hr_dossier`):
  `group_hr_team_manager` "Team Manager" (implies `base.group_user`),
  `group_hr_it` "IT Provisioning",
  `group_hr_payroll` "HR Payroll" (implies `hr.group_hr_user`),
  `group_hr_talent` "Talent Acquisition" (implies `hr.group_hr_user`),
  `group_hr_admin` "HR Administration" (implies `hr.group_hr_manager`),
  `group_hr_head` "HR Manager" (implies `group_hr_admin`, `group_hr_talent`, `group_hr_payroll`).
- Produces on `res.company`: `his_hr_admin_user_id`, `his_hr_head_user_id`, `his_hr_it_user_id`, `his_hr_payroll_user_id` (Many2one `res.users`, editable in Settings), and
  `res.company._his_hr_user(role: str) -> res.users` with `role` in `{"admin", "head", "it", "payroll"}`: the configured user, else the first active user (lowest id) of the matching group, else `base.user_admin`.
- Produces `tests/common.py::HisHrCase(TransactionCase)` with: `cls.head_user`, `cls.admin_user`, `cls.it_user`, `cls.payroll_user`, `cls.manager_user` (Team Manager), each with an employee; `cls.manager_emp`; `cls.employee` (staff, `parent_id = manager_emp`, no user); `cls.teacher` (employee whose `person_id.type_personne = "enseignant"`, same manager); a current `hr.version` on `employee` and `teacher` with `contract_type_id = his_hr_base.contract_type_dz_cdd`; company role holders set to these users.
- Roles in `his_role_catalogue` (all `forcecreate="0"`, `group_ids` = the one group): `role_team_manager`, `role_hr_it`, `role_hr_payroll`, `role_talent_acquisition`, `role_hr_administration`, `role_hr_manager`.

- [ ] **Step 1: Write the failing tests** in `his_hr_dossier/tests/test_roles.py`

```python
def test_head_holds_every_hr_group(self):
    for xmlid in ("group_hr_admin", "group_hr_talent", "group_hr_payroll"):
        self.assertTrue(self.head_user.has_group(f"his_hr_dossier.{xmlid}"))


def test_admin_reads_contract_dates(self):
    # trial_date_end est groups=hr.group_hr_manager dans le coeur
    self.assertTrue(self.admin_user.has_group("hr.group_hr_manager"))


def test_team_manager_is_not_hr(self):
    self.assertFalse(self.manager_user.has_group("hr.group_hr_user"))


def test_role_holder_fallback(self):
    company = self.env.company
    company.his_hr_head_user_id = False
    self.assertEqual(company._his_hr_user("head"), self.head_user)  # seul membre du groupe


def test_catalogue_roles_grant_their_group(self):
    role = self.env.ref("his_role_catalogue.role_hr_administration")
    self.assertIn(self.env.ref("his_hr_dossier.group_hr_admin"), role.group_ids)
```

- [ ] **Step 2: Run** the test command (dossier only). Expected: install error (module missing).
- [ ] **Step 3: Implement** the files above. Menus: a "HR Files" menu under `hr.menu_hr_root`, visible to `group_hr_talent,group_hr_admin,group_hr_payroll,group_hr_it,group_hr_team_manager`; a "Configuration" submenu for `group_hr_admin`. Settings block "HR Files" with the four role holders and the eight parameters of Global Constraints.
- [ ] **Step 4: Run** the test command. Expected: PASS, including `his_access_base` policy tests and `his_role_catalogue` tests.
- [ ] **Step 5: Commit** `[ADD] his_hr_dossier : socle RH, groupes et titulaires des roles`.

---

### Task 2: Employee file (document types, documents, completeness, retention review)

**Files:**
- Create: `his_hr_dossier/models/his_hr_document_type.py`, `models/his_hr_document.py`, `models/hr_employee.py`, `views/his_hr_document_views.xml`, `views/hr_employee_views.xml`, `data/his_hr_cron.xml`, `tests/test_documents.py`
- Modify: `security/ir.model.access.csv`, `security/his_hr_dossier_security.xml` (record rules), `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `his.hr.document.type`: `name` (Char, translate), `confidentiality` (Selection `public|hr|hr_restricted|sensitive`, required, default `hr`), `medical` (Boolean), `retention_months` (Integer, 0 = keep), `stage` (Selection `hiring|contract|departure`), `contract_type_ids` (Many2many `hr.contract.type`, empty = all), `active`.
- `his.hr.document`: `employee_id` (required, `ondelete="cascade"`), `type_id` (required), `file` (Binary, `attachment=True`), `file_name`, `state` (Selection `missing|uploaded|rejected|accepted`, default `missing`), `reject_reason`, `checked_by_id`, `checked_on` (Date), `confidentiality` (related, stored), `medical` (related, stored), `retention_until` (Date, computed stored: `checked_on` or creation date + `retention_months`; empty when 0), `retention_flagged` (Boolean). Unique (`employee_id`, `type_id`). Methods `action_accept()`, `action_reject(reason: str)`.
- `hr.employee._his_missing_document_types(stage: str) -> his.hr.document.type`: required types for that stage and the current version's `contract_type_id`, minus types with an `accepted` document.
- `hr.employee.his_document_ids` (One2many, `groups="hr.group_hr_user"`).
- `his.hr.document._cron_retention_review()`: one activity per document past `retention_until` and not flagged, to `_his_hr_user("admin")`, then flags it. Never deletes.
- Record rules on `his.hr.document` (rules of different groups add up):
  `hr.group_hr_user`: `confidentiality in (public, hr)`;
  `group_hr_admin`: `confidentiality in (public, hr, hr_restricted)` or (`confidentiality == sensitive` and `medical`);
  `group_hr_head`: all;
  `group_hr_team_manager` (read only): `confidentiality == public` and `employee_id child_of user.employee_ids`.

- [ ] **Step 1: Write the failing tests** in `tests/test_documents.py`: `test_missing_types_follow_contract_type` (a CDI-only type is not missing for the CDD employee; a type with no contract type is), `test_accepted_document_is_not_missing`, `test_reject_needs_reason` (`UserError` on empty reason), `test_retention_review_flags_once` (run the cron twice: one activity, document still exists), `test_confidentiality_rules` (as `with_user`: HR Officer reads `hr` not `hr_restricted`; admin reads `sensitive` only when `medical`; head reads all; Team Manager reads `public` of `employee` but not of an employee outside its team), `test_team_manager_cannot_write`.
- [ ] **Step 2: Run** the test command. Expected: FAIL (models missing).
- [ ] **Step 3: Implement** the models, views (document list on the employee form in an "HR File" tab for `hr.group_hr_user`; document types under Configuration), the weekly cron `ir_cron_document_retention`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[ADD] his_hr_dossier : dossier du salarie, pieces exigees et conservation`.

---

### Task 3: Deadline calendar

**Files:**
- Create: `his_hr_dossier/models/his_hr_deadline.py`, `models/hr_version.py`, `views/his_hr_deadline_views.xml`, `tests/test_deadlines.py`
- Modify: `models/hr_employee.py` (archive hook), `data/his_hr_cron.xml`, `security/*`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `his.hr.deadline`: `employee_id` (required), `kind` (Selection `trial_end|contract_end|cnas_filing|cnas_end|cnas_exit|medical_visit|document_expiry`), `date` (required), `res_model` (Char), `res_id` (Many2oneReference on `res_model`), `owner_id` (`res.users`), `alert_days`, `reminder_days`, `escalation_days` (Integer), `state` (Selection `open|alerted|reminded|escalated|done|cancelled`, default `open`), `name` (computed: kind label + employee). Rules: HR groups read; `group_hr_admin` writes; Team Manager reads its team's.
- `his.hr.deadline._his_sync(source: models.Model, kind: str, date: date|False, employee, owner=None, alert_days=None, reminder_days=None, escalation_days=None) -> his.hr.deadline`: upsert on (`res_model`, `res_id`, `kind`) among non-`done` records. Falsy `date` cancels the open one. A changed date resets `state` to `open`. Defaults: the three `his_hr.deadline_*` parameters, owner `_his_hr_user("admin")`.
- `deadline.action_done()`, `deadline.action_cancel()`.
- `his.hr.deadline._cron_process(today: date = None)`, daily (`ir_cron_deadline_process`), in this order per record (by date):
  `open` and `date - alert_days <= today` → `_his_on_alert()`, state `alerted`;
  `alerted` and `date - reminder_days <= today` → `_his_on_reminder()`, state `reminded`;
  `reminded` and `date - escalation_days <= today` → `_his_on_escalation()`, state `escalated`.
  A record jumps at most one state per run, so a late start never fires all three at once.
- Default hooks: `_his_on_alert()` and `_his_on_reminder()` schedule a `mail.mail_activity_data_todo` activity for `owner_id` on the deadline; `_his_on_escalation()` does the same for `_his_hr_user("head")`. Subclasses override per kind and call `super()` for the others.
- Contract sync: `hr.version` `create`/`write` touching `trial_date_end`, `contract_date_end` or the employee's current version calls `employee._his_sync_contract_deadlines()`, which syncs `trial_end` and `contract_end` with `source = employee` from `employee.sudo().current_version_id`. Archiving an employee cancels its open deadlines.

- [ ] **Step 1: Write the failing tests** in `tests/test_deadlines.py`:

```python
def test_contract_end_creates_one_deadline(self):
    self.employee.version_id.sudo().contract_date_end = date(2027, 3, 31)
    dl = self.Deadline.search([("employee_id", "=", self.employee.id), ("kind", "=", "contract_end")])
    self.assertEqual(len(dl), 1)
    self.assertEqual(dl.date, date(2027, 3, 31))
```
  and, same file:
  - `test_moving_the_date_after_alert_reopens` (Review Focus 2): alert at J-30, then move the date by +60 days: same record, state `open`, new date.
  - `test_clearing_the_date_cancels` (Review Focus 2): `contract_date_end = False` gives state `cancelled`, no open record left.
  - `test_cron_steps_one_state_per_run`: date = today + 5; first run `alerted` only, second `reminded`, third `escalated`.
  - `test_cron_twice_same_day_no_duplicate_activity`: two runs with the same `today` leave one activity.
  - `test_escalation_goes_to_hr_head`: activity user == `company._his_hr_user("head")`.
  - `test_teacher_gets_deadlines_too`: the first test on `self.teacher`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** List view grouped by kind with a calendar view on `date`; menu "HR Files > Deadlines".
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[ADD] his_hr_dossier : echeancier unique alimente par les contrats`.

---

### Task 4: Acknowledgements and the personal-link page

**Files:**
- Create: `his_hr_dossier/models/his_hr_acknowledgement.py`, `controllers/__init__.py`, `controllers/acknowledgement.py`, `views/his_hr_acknowledgement_views.xml`, `views/acknowledgement_templates.xml` (public page), `data/mail_templates.xml`, `tests/test_acknowledgement.py`
- Modify: `__init__.py`, `security/*`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `his.hr.acknowledgement`: `name` (what is acknowledged), `employee_id`, `res_model`, `res_id` (Many2oneReference), `document` (Binary, attachment) + `document_name`, `document_sha256` (Char), `token` (Char, unique index, `secrets.token_urlsafe(32)`, `groups="base.group_system"`), `expires_on` (Date: today + `his_hr.ack_expiry_days`), `state` (Selection `pending|signed|paper|expired|cancelled`), `signed_name`, `signed_at` (Datetime), `signed_ip`, `paper_scan` (Binary, attachment), `is_done` (computed: `state in (signed, paper)`).
- `his.hr.acknowledgement._his_request(record, name: str, report_xmlid: str, employee) -> his.hr.acknowledgement`: renders `report_xmlid` for `record` to PDF, stores it with its SHA-256, creates the token, emails `mail_template_ack_request` to `employee.private_email` or `employee.work_email` (no email: stays `pending`, HR prints and uses the paper route).
- `ack._his_sign(typed_name: str, ip: str) -> bool`: only when `pending`, not expired, and `typed_name` (stripped, case-insensitive) equals `employee_id.name`; sets the signature fields and state `signed`; returns False otherwise. Then calls `_his_notify_source()`.
- `ack.action_mark_paper()` (HR Administration, requires `paper_scan`): state `paper`, then `_his_notify_source()`.
- `ack._his_notify_source()`: `self.env[res_model].browse(res_id)._his_on_acknowledged(self)` when the source defines it.
- Daily `_cron_expire()` (in `ir_cron_deadline_process`'s file): `pending` past `expires_on` → `expired`. HR can `action_resend()` (new token, new expiry).
- Routes (`auth="public"`, `website=False`): `GET /his/hr/ack/<string:token>` (page: name, PDF link, typed-name form, or a status message), `POST /his/hr/ack/<string:token>` (CSRF on, signs), `GET /his/hr/ack/<string:token>/pdf`. Unknown token: same "link not valid" page with HTTP 404. The page shows the employee's first name only.

- [ ] **Step 1: Write the failing tests** in `tests/test_acknowledgement.py` (`HttpCase` for the routes, `HisHrCase` for the model): `test_request_stores_pdf_hash` (hash equals `sha256` of stored bytes), `test_sign_with_matching_name`, `test_sign_refuses_other_name`, `test_second_sign_is_refused` (Review Focus 3: second POST shows "already signed", `signed_at` unchanged), `test_expired_link_cannot_sign` (Review Focus 3), `test_unknown_token_is_404` (Review Focus 3), `test_paper_route_needs_scan`, `test_source_callback_called` (a test model or a mocked `_his_on_acknowledged` receives the ack once).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Page uses `web.frontend_layout`, brand colours via CSS variables (navy `#003874`, teal `#00acc0`), mobile-first, one form.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[ADD] his_hr_dossier : decharges par lien personnel, repli papier scanne`.

---

### Task 5: `his_hr_lifecycle` skeleton and contract reviews (W2-05)

**Files:**
- Create: `his_hr_lifecycle/__init__.py`, `__manifest__.py`, `README.md`, `models/__init__.py`, `models/his_hr_contract_review.py`, `models/his_hr_deadline.py` (extends `_his_on_alert`), `security/his_hr_lifecycle_security.xml`, `security/ir.model.access.csv`, `data/survey_contract_evaluation.xml`, `report/contract_review_reports.xml` (confirmation, renewal amendment, end-of-contract notice), `views/his_hr_contract_review_views.xml`, `views/menus.xml`, `i18n/fr.po`, `tests/__init__.py`, `tests/test_contract_review.py`
- Modify: `security` (group `group_hr_talent` and `group_hr_head` gain `survey.group_survey_user` / `survey.group_survey_manager` through `implied_ids` records in this module)

**Interfaces:**
- Consumes: `his.hr.deadline._his_on_alert`, `his.hr.acknowledgement._his_request`, `res.company._his_hr_user`, `HisHrCase`.
- `his.hr.contract.review`: `employee_id`, `kind` (Selection `trial_end|contract_end`), `due_date`, `deadline_id`, `manager_user_id` (computed at creation: `employee.parent_id.user_id`, else `_his_hr_user("head")`), `survey_input_id` (`survey.user_input`), `recommendation` (Selection `confirm|renew|end`), `manager_comment` (Text), `hr_evaluation` (Html, Talent Acquisition), `decision` (Selection `confirm|renew|end`), `new_end_date` (Date, required when `decision == renew`), `decided_by_id`, `decided_on`, `ack_id`, `departure_id` (set in Task 7), `state` (Selection `sent|evaluated|decided|notified|done`).
- `his.hr.deadline._his_on_alert()` override: for `trial_end`/`contract_end`, creates the review if none is open for that deadline, then `super()`.
- `his.hr.deadline._his_on_reminder()` override: for `trial_end`/`contract_end`, the J-15 reminder goes to the review's `manager_user_id` (W2-05 Δ4), not to the deadline owner; other kinds call `super()`. Escalation at J-7 stays the default (HR Manager).
- Tests import the shared fixture with `from odoo.addons.his_hr_dossier.tests.common import HisHrCase`.
- `review._his_send_evaluation()`: `survey_contract_evaluation.sudo()._create_answer(user=manager_user_id, check_attempts=False)`, emails the link `survey_input_id.get_start_url()`, schedules an activity for the manager due at `due_date - escalation_days`.
- `review.action_submit_recommendation()` (manager; requires `recommendation`): state `evaluated`, marks `deadline_id` done (stops the J-15 and J-7 reminders).
- `review.action_decide()` (only `group_hr_head`, checked server-side; requires `decision`): state `decided`; `renew` writes `new_end_date` to the current version's `contract_date_end` (must be later than the old date, else `UserError`); then `_his_request` with the matching report (`confirm` → confirmation, `renew` → amendment, `end` → end notice), state `notified`.
- `review._his_on_acknowledged(ack)`: state `done`; creates an `hr.resume.line` on the employee (name "Probation evaluation: <decision>" or "Contract review: <decision>", date = `decided_on`, description = `hr_evaluation` as plain text).
- Rules: Team Manager reads and writes `recommendation`/`manager_comment` on reviews where `employee_id child_of user.employee_ids`; Talent Acquisition writes `hr_evaluation`; HR roles read.

- [ ] **Step 1: Write the failing tests** in `tests/test_contract_review.py`: `test_alert_creates_review_and_survey_invitation` (one review, one `survey.user_input` for the manager's partner), `test_no_second_review_on_rerun`, `test_reminder_goes_to_manager` (J-15 activity user == `manager_user`), `test_employee_without_manager_goes_to_head` (Review Focus 1: `parent_id = False` → `manager_user_id == head_user`), `test_recommendation_stops_reminders` (deadline `done`; a later cron run creates no reminder), `test_only_head_decides` (`AccessError`/`UserError` for admin_user), `test_renew_moves_contract_end_and_deadline` (new deadline date = `new_end_date`), `test_renew_needs_later_date`, `test_ack_closes_review_and_adds_resume_line`, `test_teacher_review` (same flow on `self.teacher`).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Survey data `noupdate="1"`, `access_mode="token"`, placeholder questions (overall rating, strengths, areas to improve, recommendation). Menu "HR Files > Contract Reviews". Report wording is placeholder, filled from the record (employee, job, dates, decision).
- [ ] **Step 4: Run** the full test command. Expected: PASS.
- [ ] **Step 5: Commit** `[ADD] his_hr_lifecycle : evaluation a J-30 avant fin d'essai ou de CDD`.

---

### Task 6: CNAS reduction file

**Files:**
- Create: `his_hr_lifecycle/models/his_hr_cnas_reduction.py`, `models/hr_employee.py` (button + count), `views/his_hr_cnas_reduction_views.xml`, `data/his_hr_lifecycle_cron.xml`, `tests/test_cnas.py`
- Modify: `security/*`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `his.hr.cnas.reduction`: `employee_id`, `start_date` (hire or signature date), `filing_due` (computed stored: `start_date + his_hr.cnas_filing_days`), `state` (Selection `to_file|filed|granted|refused`), `filed_on`, `decision_on`, `decision_file` (Binary, attachment), `reduction_end` (Date), `last_reminder_on`.
- `his.hr.cnas.reduction._his_open_for(employee, start_date: date) -> his.hr.cnas.reduction`: idempotent per employee while not `refused`; syncs a `cnas_filing` deadline on `filing_due` (alert and reminder days 0 and 3, escalation 1, so the 10-day window is followed). PR 2 calls it at signature; PR 1 exposes it as an employee button "Open CNAS reduction file" for `group_hr_admin`.
- `action_filed()` → `filed`, `cnas_filing` deadline done. `action_granted()` (requires `decision_file` and `reduction_end`) → `granted`, activity to `_his_hr_user("payroll")`, `cnas_end` deadline on `reduction_end`. `action_refused()` (requires `decision_file`) → `refused`, payroll informed.
- Daily `_cron_remind_pending()`: `filed` and (`last_reminder_on` empty or older than `his_hr.cnas_reminder_days`) → activity to `_his_hr_user("admin")`, `last_reminder_on = today`.

- [ ] **Step 1: Write the failing tests** in `tests/test_cnas.py`: `test_open_sets_filing_deadline_ten_days`, `test_open_twice_is_idempotent`, `test_filed_closes_filing_deadline`, `test_granted_needs_decision_and_end`, `test_granted_informs_payroll_and_adds_end_deadline`, `test_pending_reminder_period` (runs on day 0, not on day 5, again on day 15).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement**, menu "HR Files > CNAS Reductions".
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[ADD] his_hr_lifecycle : dossier d'abattement CNAS et son echeance`.

---

### Task 7: Departure

**Files:**
- Create: `his_hr_lifecycle/models/his_hr_departure.py`, `models/his_hr_departure_line.py`, `models/his_hr_exit_reason.py`, `models/stock_lot.py`, `data/his_hr_departure_data.xml` (departure reasons, exit reasons, exit-interview survey), `report/departure_reports.xml` (resignation reply, end notice, work certificate, final-settlement receipt), `views/his_hr_departure_views.xml`, `views/stock_lot_views.xml`, `tests/test_departure.py`
- Modify: `models/his_hr_contract_review.py` (`end` decision opens a departure), `models/hr_employee.py` (smart buttons), `data/his_hr_lifecycle_cron.xml`, `security/*`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `stock.lot.his_holder_employee_id` (Many2one `hr.employee`, "Held by", `groups="hr.group_hr_user,stock.group_stock_manager"`), shown on the lot form and as an "Assets held" smart button on the employee.
- `his.hr.exit.reason`: `name` (translate), `sequence`, `active`. Data: Salary, Management, Career growth, Workload, Personal or family, Relocation, Studies, Other.
- `his.hr.departure`: `employee_id`, `reason` (Selection `resignation|contract_end|trial_failed|other`), `departure_reason_id` (computed from `reason` through four `hr.departure.reason` records created in data), `resignation_received_on` (required when `resignation`), `notice_days` (Integer), `effective_date` (required), `state` (Selection `draft|notified|in_progress|effective|closed|cancelled`), `line_ids`, `clearance_validated_by_id`, `clearance_validated_on`, `handover_note` (Html), `exit_reason_id` (HR level), `exit_input_id` (`survey.user_input`, `groups="his_hr_dossier.group_hr_head"`), `leave_balance_days` (Float), `overtime_hours` (Float) (both typed by HR until Wave 2), `notice_ack_id`, `certificate_ack_id`, `settlement_ack_id`, `last_asset_reminder_on`, `review_id`.
- `his.hr.departure.line`: `departure_id`, `kind` (Selection `asset|access|handover`), `name`, `lot_id` (`stock.lot`), `done`, `done_by_id`, `done_on`.
- `departure.action_register()` (`group_hr_admin`; `draft` → `notified`): validates the reason fields; builds lines (one `asset` line per lot with `his_holder_employee_id == employee`; `access` lines "Odoo account", "Email", "Badge", "Directory account", "Group chats"; one `handover` line); `notice_ack_id = _his_request` with the resignation reply (`resignation`) or end notice (other reasons); activities: manager (handover and clearance, `manager_user` fallback head as in Task 5), IT (revoke accesses, due `effective_date`), payroll (final settlement, due `effective_date`); sends the exit-interview survey to the employee. State `in_progress`.
- `departure.action_validate_clearance()` (manager of the employee or `group_hr_admin`): requires every `asset` line done; returning an asset clears the lot's holder.
- Daily `_cron_departures(today=None)`:
  `in_progress` and `effective_date <= today` → `_his_make_effective()`: runs `hr.departure.wizard` for the employee with `departure_reason_id`, `departure_date = effective_date`, `remove_related_user=True`, context `employee_termination=True`; marks the "Odoo account" line done when the user was archived; syncs a `cnas_exit` deadline at `effective_date + his_hr.cnas_exit_days`; generates `certificate_ack_id` and `settlement_ack_id`; state `effective`.
  Undone `asset` lines and `effective_date <= today` and `last_asset_reminder_on` older than `his_hr.asset_reminder_days` → email to the employee, activity to `_his_hr_user("admin")`.
- `departure.action_close()` (`group_hr_admin`): requires clearance validated, `certificate_ack_id.is_done`, `settlement_ack_id.is_done`, and the `cnas_exit` deadline done; state `closed`.
- `his.hr.contract.review` decision `end` creates a departure (`reason = trial_failed` for `trial_end`, `contract_end` otherwise; `effective_date = due_date`) and links it as `departure_id`.
- Rules: Team Manager reads departures of its team and writes only `handover_note` and lines; IT reads departures in `in_progress|effective` (no `exit_*`, no amounts: those fields carry `groups=` HR groups); HR groups read; `group_hr_admin` writes.

- [ ] **Step 1: Write the failing tests** in `tests/test_departure.py`:
  `test_resignation_needs_receipt_date`,
  `test_register_builds_lines_from_held_assets` (two lots held → two asset lines, five access lines, one handover line),
  `test_register_sends_notice_and_tasks` (notice ack created; activities for manager, IT, payroll),
  `test_clearance_needs_all_assets_back`,
  `test_effective_runs_native_departure` (employee archived, `departure_date` and `departure_reason_id` set by the wizard, user archived),
  `test_effective_keeps_shared_user` (Review Focus 5: user linked to another active employee stays active),
  `test_effective_without_user` (Review Focus 5),
  `test_asset_reminder_period`,
  `test_close_needs_documents_and_cnas_exit`,
  `test_review_end_opens_departure`,
  `test_teacher_departure_touches_no_campus_model` (Review Focus 4: snapshot `write_date` of every record of models whose name starts with `campus.` or `insite.` that exist in the registry before and after the full flow on `self.teacher`; they must be equal; skipped models absent from the registry are fine),
  `test_employee_without_manager_clearance_goes_to_head` (Review Focus 1),
  `test_exit_answers_hidden_from_hr_officer`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Views: departure form with a status bar, lines as a checklist, the three acknowledgements as smart buttons; "Register Departure" button on the employee form for `group_hr_admin`; menu "HR Files > Departures".
- [ ] **Step 4: Run** the full test command. Expected: PASS.
- [ ] **Step 5: Commit** `[ADD] his_hr_lifecycle : depart, restitution, quitus et documents de fin de contrat`.

---

### Task 8: Translations, full CI replay, staging check

**Files:**
- Modify: `his_hr_dossier/i18n/fr.po`, `his_hr_lifecycle/i18n/fr.po`, `his_role_catalogue/i18n/fr.po`, both `README.md`

- [ ] **Step 1: Export** each module's terms from `hr_run` (`odoo --addons-path=... i18n export -c ... -d hr_run -o /mnt/ws/x.pot <module>`, `--entrypoint odoo`) and check every `msgid` has a French `msgstr` in `fr.po`, including the model names of `hr.employee`, `hr.version`, `stock.lot`, `res.company`, `res.config.settings`, `his.hr.deadline` (inherited in lifecycle).
- [ ] **Step 2: Lint** the whole repo: `ruff check .`, `ruff format --check .` (also formats Python blocks in this plan and the spec), `pylint --rcfile=.pylintrc` on the `MODULES` list, `python tools/verifier_polices.py`.
- [ ] **Step 3: Replay the CI test job** on a fresh database (the `ci.yml` steps, full `MODULES` with the two new ones). Expected: `0 failed, 0 error(s)` and no test count drop on the other modules versus `origin/main`.
- [ ] **Step 4: Install on staging** (`odoo-upgrade --install his_hr_dossier,his_hr_lifecycle` on the VPS, `-u his_role_catalogue`), put the six roles on the `[FICTIF]` positions, set the four role holders, load sample contracts, and click through as HR Manager, HR Administration, Team Manager and IT: a contract review from alert to resume line, a resignation from registration to closure, a personal link on a phone. Screenshot each and look at them.
- [ ] **Step 5: Commit** `[I18N] his_hr_dossier, his_hr_lifecycle : traductions francaises`, push the branch, open the PR.
