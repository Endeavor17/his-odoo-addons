# HR Wave 2, PR 1: leave, sickness and employee accounts (`his_hr_leave`)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new module, `his_hr_leave`. Every employee gets an Odoo account and requests leave in Odoo's own Time Off. Leave is counted in calendar days, annual leave is granted each 1 July for the past reference year, managers approve with a reminder and an escalation, and each validated leave produces a leave certificate in the employee's file and a line in the legal register. Sickness, work accidents and maternity are declared with a certificate that the manager cannot read, checked by HR Administration from a checklist, with a 48 h countdown for work accidents and a return visit before the end.

**Architecture:** Native `hr_holidays` carries requests, balances and approval. `his_hr_leave` adds HIS leave types (data), a calendar-day duration, the approval deadline cron, a refusal wizard with a mandatory reason, the certificate and register reports, the yearly allocation, the certificate move into the Wave 1 employee file (`his.hr.document`), two new deadline kinds on the Wave 1 deadline calendar, and a medical visit record. The Employee self-service group is added to every position's groups by overriding `hr.job._his_groupes_du_poste`, so the existing role reconciliation of `his_access_base` grants and reviews it.

**Tech Stack:** Odoo 19 Community (`odoo:19.0@sha256:dd9013e669caaa23d26765dc55814655eaeecca7cfc2c265dbabae913bce22fd`), Python, QWeb reports, `hr_holidays`.

**Spec:** `docs/superpowers/specs/2026-12-01-hr-wave2-time-to-pay-design.md`, sections 2, 3, 6.1, 6.2, 6.3, 6.6, 7, 8 step 1. Wave 1 interfaces used as they are: `his.hr.deadline._his_sync(...)`, `res.company._his_hr_user(role)`, `res.users._his_lang_env()`, `his.hr.document`, `his.hr.hiring._his_setup()`.

## Rulings (decided without asking, per Mohamed's instruction; he reviews them at the end)

1. **Several documents per type.** `his.hr.document.type` gets `multiple` (Boolean). The Wave 1 SQL constraint `unique(employee_id, type_id)` becomes a partial unique index `WHERE multiple IS NOT TRUE` (stored related `multiple` on the document). A pre-migration of `his_hr_dossier` 19.0.1.3.0 drops the old constraint by name. Needed because leave certificates, sickness certificates and payslips repeat.
2. **Employee self-service group lives in `his_hr_leave`**, reaches every account through `hr.job._his_groupes_du_poste()` (super plus the group). No catalogue role: it is not tied to a position. An employee with no job keeps the access-review issue `no_job`, as today.
3. **Native groups wired by implication** (data in `his_hr_leave`): Team Manager implies `hr_holidays.group_hr_holidays_responsible`; HR Administration implies `hr_holidays.group_hr_holidays_user`. HR Payroll gets no Time Off group; it reads certificates through the document rule.
4. **HR approval has a recipient even when a leave type has no responsible**: `_get_responsible_for_approval` falls back to `company._his_hr_user("admin")` for the HR step.
5. **Refusal reason is mandatory.** `hr.leave.action_refuse` on a non-sudo call without `his_refuse_reason` in context returns the wizard `his.hr.leave.refuse.wizard` instead of refusing. The wizard refuses with the reason in context and posts the reason to the employee.
6. **Calendar days** through a type flag `his_calendar_days` (default True on HIS day-based types): duration = calendar days from `request_date_from` to `request_date_to`, minus company public holidays unless the type's native `include_public_holidays_in_duration` is set. Half-day and hour requests keep the native count.
7. **Annual leave without an accrual plan.** Each 1 July (month from `his_hr.leave_reference_month`, default 7) a cron creates, per active employee, one validated allocation of type "Annual Leave" for the reference year just ended, valid from that 1 July to the next 30 June (no carry-over past it). Days = min(30, 2.5 × eligible days / 30) rounded to the nearest 0.5. Eligible days = days under contract in the period minus `_his_non_accruing_days(start, end)` (unpaid leave in this PR; PR 2 adds unjustified absence). The employee sees "Accruing" (same formula on the current period so far) on their profile. **The spec's "usable as earned" setting is not built** (YAGNI; the legal scheme is the default).
8. **Opening balances by Odoo's own import** of `hr.leave.allocation` (template CSV shipped in `his_hr_leave/data/templates/opening_balances.csv`, explained in the README). No custom wizard.
9. **Certificate storage.** On create/write of a leave whose type has `his_certificate` set, every attachment on the leave is moved (res_model/res_id rewritten) onto a new `his.hr.document` of type "Absence Certificate" (Sensitive, medical, multiple, employee-visible, payroll-visible), linked by `leave_id`. The leave form shows a button to the document for HR. The manager reads the leave but no longer any attachment.
10. **Checklists and procedures are activity plans** (`mail.activity.plan`, native, editable by HR without code): one "Conformity check" and one "Procedures" plan per certificate type, launched on declaration, assigned to HR Administration. Procedure plans ship empty of steps except one placeholder "List the procedures for this absence type".
11. **48 h is two calendar days** on the date-based deadline calendar: new kind `work_accident` dated declaration date + `his_hr.work_accident_hours`/24 (rounded up), `alert_days` = that number (alerted at once), `reminder_days` 1, `escalation_days` 0. New kind `return_visit` dated the leave end, `alert_days` = `his_hr.return_visit_days` (5).
12. **Medical visit record** `his.hr.medical.visit` (employee, kind hiring/periodic/return/other, date, result fit/fit_restricted/unfit, restrictions Text). Saving a result closes the open `medical_visit` and `return_visit` deadlines of that employee. `hr.employee.his_fitness` (related latest result) has `groups="his_hr_dossier.group_hr_team_manager,hr.group_hr_user"`; restrictions only on the visit (Sensitive rule).
13. **Accounts.** `hr.employee._his_ensure_user()`: login = `work_email` else `matricule_institutionnel`, else skipped with a reason. Created with `no_reset_password` and, when there is an email, Odoo's invitation (`action_reset_password`). The first-login sheet wizard sets a fresh random password per selected user and renders it once in a PDF; nothing is stored.
14. **Late declaration** = `create_date - date_from > his_hr.sick_transmission_hours` hours: Boolean `his_late` on the leave, shown in HR lists.

## Global Constraints

- Branch `feature/hr-wave2-pr1` in worktree `.worktrees/hr-wave2-pr1`, cut from `docs/hr-wave2-design` (carries the spec and this plan). PR against `main`, never stacked.
- Versions: `his_hr_leave` 19.0.1.0.0 (new). `his_hr_dossier` 19.0.1.3.0 (constraint migration). `his_hr_lifecycle` unchanged unless a hook is needed (then 19.0.1.3.0, fields/data only).
- `his_hr_leave` depends on `his_hr_lifecycle`, `hr_holidays`. Never on `campus_*` or `insite_*`. Added to `MODULES` in `.github/workflows/ci.yml`.
- English source strings with `i18n/fr.po` (model names of every `_inherit` included). French unaccented-ASCII code comments. No ACL on `base.group_user` for `his_` models.
- Every new `hr.employee` field not on `hr.employee.public` carries `groups=` (the `pos_hr` blank-till lesson).
- Parameters (`ir.config_parameter`, `noupdate="1"`, file `his_hr_leave/data/his_hr_leave_params.xml`, shown in a "Leave" block of HR Files settings, each labelled "to validate"): `his_hr.leave_approval_hours` 48, `his_hr.leave_escalation_hours` 48, `his_hr.leave_reference_month` 7, `his_hr.sick_transmission_hours` 48, `his_hr.work_accident_hours` 48, `his_hr.return_visit_days` 5.
- Mail templates `noupdate="1"`, `use_default_to` False.
- Commits by Endeavor, **no `Co-Authored-By` trailer**. Messages `[IMP] his_hr_dossier : ...`, `[ADD] his_hr_leave : ...`.
- Docker is a snap: pipe output through `| cat > file`, never into `head`.

**Test command:** scripts copied from `~/odoo-test-scripts/hr-wave1-pr3/` into the worktree root (git-excluded) with `WT` = this worktree, `W` = `$WT/.superpowers/sdd/hr-wave2-pr1`, databases `hr4_base` / `hr4_run`, volume `hr4-odoo-data`. The base adds `hr_holidays` to its last `-i` line (no recruitment modules needed). Run: `check.sh "his_hr_dossier,his_hr_lifecycle,his_hr_leave" "/his_hr_dossier,/his_hr_lifecycle,/his_hr_leave"`. Pass = `0 failed, 0 error(s) of N tests`. Write a whole task, then run once.

## Review Focus

1. **A manager opens a sick leave of their report** (form, attachments, chatter, document search): they see type and dates, never the certificate file. → Task 5 test `test_manager_cannot_read_certificate`.
2. **A leave spanning a weekend and a public holiday**: calendar-day count excludes only the public holiday; a half-day request keeps the native count. → Task 3 test `test_calendar_days_skip_public_holiday`.
3. **Batch account creation on messy data**: an employee with neither email nor matricule, one already linked to a user, one whose email is already a login: the batch finishes, creates the others, and reports each skip with its reason. → Task 2 test `test_batch_accounts_skips_with_reasons`.
4. **A cashier without HR rights still loads the till**: every `hr.employee` field added by `his_hr_leave` is grouped or public. → Task 2 test `test_new_employee_fields_are_grouped`.
5. **A leave validated, sent back to approval and validated again**: one certificate document per leave, regenerated, never two. → Task 3 test `test_certificate_regenerated_not_duplicated`.

---

### Task 1: Several documents per type (`his_hr_dossier`)

**Files:**
- Modify: `his_hr_dossier/models/his_hr_document_type.py` (field `multiple`), `his_hr_dossier/models/his_hr_document.py` (stored related `multiple`, replace `_employee_type_uniq` by `models.UniqueIndex("(employee_id, type_id) WHERE multiple IS NOT TRUE", ...)`), `his_hr_dossier/views/his_hr_document_views.xml` (type form), `__manifest__.py` (19.0.1.3.0), `i18n/fr.po`
- Create: `his_hr_dossier/migrations/19.0.1.3.0/pre-migrate.py` (`ALTER TABLE his_hr_document DROP CONSTRAINT IF EXISTS his_hr_document_employee_type_uniq`)
- Test: `his_hr_dossier/tests/test_documents.py`

**Interfaces:**
- Produces: `his.hr.document.type.multiple` (Boolean, default False), `his.hr.document.multiple` (related, stored).

- [ ] **Step 1: Tests** `test_multiple_type_allows_several_documents` (two docs of a `multiple=True` type on `self.employee` both created) and `test_single_type_still_unique` (second doc of a non-multiple type raises `psycopg2.errors.UniqueViolation` inside `mute_logger("odoo.sql_db")`).
- [ ] **Step 2: Implement** the field, the index, the migration, the view line.
- [ ] **Step 3: Run** the test command; expected PASS. Commit `[IMP] his_hr_dossier : plusieurs pieces d'un meme type (bulletins, titres, justificatifs)`.

### Task 2: Module, self-service access, accounts for every employee

**Files:**
- Create: `his_hr_leave/__init__.py`, `__manifest__.py`, `README.md`, `hooks.py` (`post_init_hook(env)`: reapply roles of every employee with a user), `security/his_hr_leave_security.xml`, `security/ir.model.access.csv`, `models/__init__.py`, `models/hr_job.py`, `models/hr_employee.py`, `models/his_hr_document_type.py`, `wizards/his_hr_first_login.py`, `wizards/his_hr_first_login_views.xml`, `report/first_login_report.xml`, `views/hr_employee_views.xml`, `views/menus.xml`, `data/his_hr_leave_params.xml`, `i18n/fr.po`, `tests/__init__.py`, `tests/common.py` (extends `his_hr_dossier.tests.common.HisHrCase` with a manager user linked to `manager_emp`, `employee` given a user), `tests/test_access.py`, `tests/test_accounts.py`
- Modify: `his_hr_lifecycle/models/his_hr_hiring.py` only through an `_inherit` in `his_hr_leave/models/his_hr_hiring.py` (call `employee._his_ensure_user()` after `super()._his_setup()`), `.github/workflows/ci.yml` (`MODULES` += `his_hr_leave`)

**Interfaces:**
- Produces: group `his_hr_leave.group_hr_employee` "Employee Self-Service" (implies `base.group_user`, privilege HR Files). `his.hr.document.type.employee_visible`, `.payroll_visible` (Booleans). Rules: employee reads own documents of employee-visible types (`[('employee_id.user_id','=',user.id),('type_id.employee_visible','=',True)]`); HR Payroll reads `payroll_visible` documents. `hr.employee._his_ensure_user() -> tuple[res.users, str | False]` (user or empty, skip reason). `hr.employee.action_his_create_users()` (server action on the employee list, HR Administration) returning a notification listing created count and skips. Wizard `his.hr.first.login` (`employee_ids`) with `action_print()`.
- Consumes: `hr.job._his_groupes_du_poste()`, `hr.employee._his_appliquer_roles_du_poste()` (his_access_base).

- [ ] **Step 1: Tests**
  - `test_every_position_grants_self_service`: an employee with a job and a user gets `group_hr_employee`; changing job keeps it.
  - `test_employee_reads_only_own_visible_documents`: own doc of an employee-visible type readable; own doc of a non-visible type and another employee's doc are not (`AccessError` on read / not found by search).
  - `test_payroll_reads_payroll_visible_medical`: payroll user reads a Sensitive medical doc whose type is payroll-visible, not one that is not (hiring medical).
  - `test_ensure_user_login_email_then_matricule`: email → login = email; no email → login = matricule; neither → no user, reason "no email and no matricule".
  - `test_batch_accounts_skips_with_reasons` (Review Focus 3).
  - `test_hiring_signature_creates_account` (reuse the PR 2 signature helper of `his_hr_lifecycle.tests.common` if present; else build a hiring and call `_his_setup`).
  - `test_first_login_sheet_sets_password_not_stored`: after `action_print`, the user can authenticate with the password returned by the wizard's report data; no field on the wizard or user stores it after the transaction.
  - `test_new_employee_fields_are_grouped` (Review Focus 4): every field of `hr.employee` whose `_module` is `his_hr_leave` is in `hr.employee.public` or has `groups`.
- [ ] **Step 2: Implement** the files above. Native group implications in `his_hr_leave_security.xml` (ruling 3).
- [ ] **Step 3: Run** the test command; PASS. Commit `[ADD] his_hr_leave : compte et libre-service pour chaque salarie`.

### Task 3: Leave types, calendar days, approval deadlines, refusal, certificate, register

**Files:**
- Create: `his_hr_leave/data/hr_leave_type_data.xml` (`noupdate="1"`), `models/hr_leave_type.py`, `models/hr_leave.py`, `wizards/his_hr_leave_refuse.py` + view, `report/leave_certificate_report.xml`, `report/leave_register_report.xml`, `models/report_leave_register.py`, `data/his_hr_leave_cron.xml`, `data/mail_templates.xml`, `data/his_hr_document_type_data.xml` ("Leave Certificate": HR, multiple, employee-visible), `views/hr_leave_views.xml`, `tests/test_leave.py`

**Interfaces:**
- Produces:
  - Leave types (xmlids `his_hr_leave.leave_type_*`): `annual` (requires allocation, validation `manager`), `unpaid` and `exceptional` (no allocation, `both`), `maternity`, `sick`, `work_accident` (no allocation, `hr`, `his_certificate` True), `medical_visit` (no allocation, `request_unit` hour, `no_validation`, `employee_requests` False). All day types `his_calendar_days` True.
  - `hr.leave.type.his_calendar_days`, `.his_certificate`, `.his_return_visit` (Boolean), `.his_return_min_days` (Integer, default 0), `.his_conformity_plan_id`, `.his_procedure_plan_id` (`mail.activity.plan`). Return-visit flags default True on `sick` and `work_accident` with `his_return_min_days` 21 ("to validate").
  - `hr.leave.his_certificate_document_id`, `.his_reminded`, `.his_escalated` (Booleans, readonly), `.his_late` (Boolean, Task 5).
  - `hr.leave._cron_his_approval_deadline()`: for `state='confirm'` (and `validate1`), age from `create_date` ≥ `leave_approval_hours` → activity "Reminder: approve the time off of %s" to the responsible, `his_reminded`; age ≥ approval + escalation hours → activity "Escalation: time off of %s waiting for approval" to `_his_hr_user("admin")`, `his_escalated`. Each once.
  - `hr.leave._his_generate_certificate()`: renders `leave_certificate_report`, writes it to the leave's `his_certificate_document_id` (creates it the first time), emails it to the employee (`work_email` or user email).
  - Report action `his_hr_leave.action_report_leave_register` on a wizard `his.hr.leave.register` (`date_from`, `date_to`, `company_id`): validated leaves overlapping the period, ordered by employee; columns matricule, employee, type, from, to, days, signature.
- Consumes: Task 1 `multiple`, Task 2 document rules.

- [ ] **Step 1: Tests**
  - `test_calendar_days_skip_public_holiday` (Review Focus 2): annual leave Sunday–the next Saturday (7 days) with one public holiday inside → 6 days; same with `include_public_holidays_in_duration` → 7; a half-day request → 0.5.
  - `test_annual_needs_manager_only`, `test_unpaid_needs_manager_then_hr` (states after each approval by the manager user then the admin user).
  - `test_hr_step_falls_back_to_admin_holder`: `sick` type with no `responsible_ids` → approval activity on `admin_user`.
  - `test_refuse_requires_reason`: manager `action_refuse()` returns an action for `his.hr.leave.refuse.wizard`, leave still `confirm`; wizard with reason refuses and the reason is in the last message.
  - `test_approval_reminder_then_escalation`: freeze time via `create_date` written by SQL; cron at +49 h → reminder on manager; at +97 h → escalation on admin; a second run adds nothing.
  - `test_certificate_on_validation`: document "Leave Certificate" created, PDF in `file`, mail queued to the employee.
  - `test_certificate_regenerated_not_duplicated` (Review Focus 5).
  - `test_register_lists_validated_leaves_in_period`: the report's `_get_report_values` returns validated leaves only, inside the period.
- [ ] **Step 2: Implement** (rulings 4, 5, 6).
- [ ] **Step 3: Run**; PASS. Commit `[ADD] his_hr_leave : types HIS, jours calendaires, delais d'approbation, titre et registre`.

### Task 4: Yearly annual-leave allocation and "accruing"

**Files:**
- Modify: `his_hr_leave/models/hr_employee.py`, `data/his_hr_leave_cron.xml` (monthly cron `_cron_his_annual_allocation`, acts only when today's month = reference month and no allocation exists yet for that period), `views/hr_employee_views.xml`
- Create: `his_hr_leave/data/templates/opening_balances.csv`, `tests/test_annual.py`

**Interfaces:**
- Produces:
  - `hr.employee._his_reference_period(on_date) -> tuple[date, date]`: the reference year containing `on_date` (1 July → 30 June by default).
  - `hr.employee._his_non_accruing_days(date_from, date_to) -> float`: validated unpaid-leave days in the range (PR 2 extends with unjustified absences).
  - `hr.employee._his_entitlement(date_from, date_to) -> float`: ruling 7 formula.
  - `hr.employee.his_annual_accruing` (Float, computed, `groups="hr.group_hr_user,his_hr_leave.group_hr_employee"`; employees see only their own record anyway through `hr.employee.public` and the profile).
  - `hr.employee._cron_his_annual_allocation(today=None)`.

- [ ] **Step 1: Tests**
  - `test_entitlement_full_year_is_30`, `test_entitlement_half_year_is_15`, `test_unpaid_leave_reduces_entitlement` (31 days unpaid → 27.5), `test_rounding_to_half`.
  - `test_cron_grants_once_valid_until_next_june`: run on 2027-07-01 → one validated allocation, `date_from` 2027-07-01, `date_to` 2028-06-30; second run creates nothing; run on 2027-08-01 creates nothing.
  - `test_accruing_shown_to_employee`: the employee user reads their own `his_annual_accruing`.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run**; PASS. Commit `[ADD] his_hr_leave : droit annuel au 1er juillet et conge en cours d'acquisition`.

### Task 5: Sickness, work accident, maternity, medical visits

**Files:**
- Create: `his_hr_leave/models/his_hr_medical_visit.py`, `models/his_hr_deadline.py` (`kind` `selection_add` `work_accident` "Work Accident Declaration", `return_visit` "Return-to-Work Visit", `ondelete` cascade), `models/his_hr_document.py` (`leave_id`), `data/mail_activity_plan_data.xml` (`noupdate="1"`: conformity plans with steps "Check the identity", "Check the dates", "Check the medical stamp", "Check the transmission delay"; procedure plans with the placeholder step), `report/work_accident_report.xml`, `views/his_hr_medical_visit_views.xml`, `tests/test_sickness.py`
- Modify: `models/hr_leave.py`, `security/` (visit: HR Administration and HR Manager full, Team Manager none; employee none), `views/hr_leave_views.xml`, `views/menus.xml`

**Interfaces:**
- Produces:
  - `hr.leave._his_move_certificates()` (ruling 9), called from `create` and `write` when attachments exist on a `his_certificate` leave. Document type xmlid `his_hr_leave.doc_type_absence_certificate`.
  - On create of a `his_certificate` leave: `his_late` (ruling 14), conformity and procedure plans launched for `_his_hr_user("admin")`, manager notified by `message_notify` with type and dates only.
  - `work_accident` leaves: `his.hr.deadline._his_sync(leave, "work_accident", date, employee, alert_days=n, reminder_days=1, escalation_days=0)` (ruling 11); `hr.leave.action_his_work_accident_filed()` closes it; report `his_hr_leave.action_report_work_accident` pre-filled from the employee.
  - Validated leave of a type with `his_return_visit` and duration ≥ `his_return_min_days`: `_his_sync(leave, "return_visit", leave.request_date_to, employee, alert_days=return_visit_days)`, plus an activity for the manager "Prepare the return of %s" dated J-5. Refused/cancelled leave cancels both deadlines (`_his_sync(..., date=False)`).
  - `his.hr.medical.visit` (ruling 12) with `action_record_result()`-free design: writing `result` closes deadlines; `hr.employee.his_fitness`, `.his_fitness_date`.
- Consumes: Task 3 types, Wave 1 `his.hr.deadline._his_sync`.

- [ ] **Step 1: Tests**
  - `test_manager_cannot_read_certificate` (Review Focus 1): employee user creates a sick leave with an attachment → no `ir.attachment` left on `hr.leave`; manager user cannot read the document nor the attachment (`AccessError`); admin user and payroll user can; employee can.
  - `test_late_declaration_flagged` (create_date 3 days after date_from).
  - `test_conformity_plan_launched_for_admin`.
  - `test_not_conform_refuse_with_reason_notifies_employee` (wizard from Task 3).
  - `test_work_accident_deadline_48h`: deadline date = declaration + 2 days, state goes `alerted` on first cron; filing closes it.
  - `test_return_visit_deadline_and_manager_activity`: 30-day sick leave → `return_visit` deadline on end date and manager activity; 3-day sick leave → none; refusing cancels.
  - `test_visit_result_closes_deadlines_and_shows_fitness`: hiring `medical_visit` and `return_visit` deadlines closed; manager reads `his_fitness`, not the restrictions.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run**; PASS. Commit `[ADD] his_hr_leave : maladie, accident du travail, maternite et visites medicales`.

### Task 6: Settings, README, translations, full CI replay

**Files:**
- Create/modify: `his_hr_leave/models/res_config_settings.py` + view (the six parameters, "to validate"), `README.md` (what it does, settings with their source, rollout: install, batch accounts, opening balances, public holidays), `i18n/fr.po` (export then translate; merge with `po.py`), `his_hr_dossier/i18n/fr.po`

- [ ] **Step 1:** i18n export for `his_hr_leave` and `his_hr_dossier`, translate every new term.
- [ ] **Step 2:** `ruff check` + `ruff format --check` + pylint-odoo as in CI.
- [ ] **Step 3:** Full CI replay (`ci_replay.sh` with `his_hr_leave` in both lists) → `0 failed, 0 error(s)`.
- [ ] **Step 4:** One fresh reviewer (opus) on the whole branch; fix Critical/Important with RED→GREEN tests; re-run the module tests.
- [ ] **Step 5:** Push, open the PR against `main` with rulings, deferred items and staging steps.
