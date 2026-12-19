# HR annual evaluation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** New module `his_hr_evaluation`: yearly campaign, self-assessment, manager evaluation with recommendations, HR opinion, HR Manager validation routed to development actions, employee signature, links from mobility and contract review.

**Architecture:** Five stored models (campaign, evaluation, criterion, three line models) plus two side models (confidential part, HR review) reached by many2one. Access = record rules mirrored on every line model + `create/write/unlink` guards by actor, state and field (pattern of `his_hr_lifecycle/models/his_hr_contract_review.py`). State moves by buttons in sudo, guarded on `env.su`.

**Tech Stack:** Odoo 19 Community, Python, QWeb (form + PDF), `his_hr_*` modules.

**Spec:** `docs/superpowers/specs/2026-12-19-hr-annual-evaluation-design.md`

## Global Constraints

- English source strings, `i18n/fr.po` and `i18n/ar.po` complete (every msgid, incl. model names and selection labels); Python comments in unaccented French.
- Depends: `his_hr_space` (brings qvp, mobility, training, lifecycle, dossier). Version `19.0.1.0.0`, license LGPL-3, author "Groupe HIS-HTC-IRA".
- Add `his_hr_evaluation` to `MODULES` in `.github/workflows/ci.yml`.
- Scale `RATINGS = [("1","Insufficient"),("2","Needs Improvement"),("3","Meets Expectations"),("4","Exceeds Expectations")]`.
- Settings (company `ir.config_parameter`, "to validate"): `his_hr.evaluation_min_seniority_months` default 3, `his_hr.evaluation_sign_days` default 10.
- Recipients of tasks: `company._his_hr_user("talent"|"head"|"director"|"admin")`; labels via `user._his_lang_env()._(...)`.
- Only `state` is tracked; chatter messages are neutral (no rating, reason or opinion text).
- Never a `related` field onto the confidential part, the HR review, or an evaluation from another model.
- Screens use `o_his_ui` (class on the view arch), rendered at 1440×900 and 390×844 in fr and ar.
- Local tests: `~/sod-fix/te.sh <name> <worktree> his_hr_evaluation /his_hr_evaluation` (base `ot_base`); full replay `~/sod-fix/ci.sh <name> <snapshot worktree>`.

## Review Focus

1. Employee with no contract start date (most staging employees): must be ON the prepared list (unknown seniority does not exclude). → `test_prepare_includes_unknown_seniority` (Task 2).
2. Employee who is also an evaluator, or an HR person evaluated: each rule only for their own records; never reads own confidential part / HR review. → `test_head_own_evaluation_hidden_parts` (Task 1).
3. Activity left open after a state change opens an access error from To do. → `test_submit_closes_employee_activity` (Task 3).
4. Evaluator replaced (manager left) while in `self`/`manager`: new evaluator gets the task, old one loses access. → `test_change_evaluator_moves_task` (Task 3).
5. Batch validation of several evaluations including one the validator cannot validate (own): whole call refused, nothing half-done. → `test_batch_validate_refuses_own` (Task 3).

---

## File Structure

```
his_hr_evaluation/
  __init__.py, __manifest__.py, README.md
  models/__init__.py
  models/common.py                      # RATINGS, STATES, helpers _his_is_hr_on(ev), _his_can_validate(ev)
  models/his_hr_evaluation_campaign.py  # campaign: prepare / launch / close, counts
  models/his_hr_evaluation.py           # evaluation: guards, flow, routing, signature, cron
  models/his_hr_evaluation_lines.py     # criterion, criterion line, objective, recommendation
  models/his_hr_evaluation_side.py      # private (confidential), review (HR only), return wizard
  models/his_hr_development_action.py   # selection_add origin "evaluation"
  models/links.py                       # mobility request + contract review computed fields
  models/res_config_settings.py
  models/mail_activity.py               # HR_KINDS entry
  data/criterion_data.xml (noupdate), data/cron.xml
  security/security.xml (rules), security/ir.model.access.csv
  views/*.xml, report/evaluation_report.xml
  i18n/fr.po, i18n/ar.po
  tests/common.py, test_access.py, test_campaign.py, test_flow.py, test_signature.py, test_links.py
```

## Interfaces (shared by all tasks)

`his.hr.evaluation.campaign`: `name` (compute "Annual Evaluation %s" % year), `year` Integer, `company_id`, `period_start`, `period_end`, `self_deadline`, `manager_deadline`, `hr_deadline` (Date, required), `state` (`draft`/`running`/`closed`), `evaluation_ids`, `count_<state>` Integer computed in sudo for each evaluation state. SQL constraint unique(company_id, year). Methods `action_prepare()`, `action_launch()`, `action_close()`, `action_open_evaluations()`, `action_open_by_department()`, `action_open_by_evaluator()`.

`his.hr.evaluation` (`mail.thread`, `mail.activity.mixin`): `campaign_id` (required, ondelete restrict), `company_id` (related campaign, stored), `year` (related, stored), `employee_id` (required), `department_id`, `job_id` (stored at creation from the employee), `evaluator_id` res.users, `state` STATES = `draft, self, manager, hr, validation, shared, done, cancelled` (tracking), `self_skipped` Bool, employee part `achievements, difficulties, career_wish` (`stay, promotion, transfer, job_change`), `career_comment, training_wish`; manager part `interview_date, overall_rating (RATINGS), strengths, improvements`; `line_ids, objective_ids, recommendation_ids` o2m; `private_id`, `review_id` m2o; final `employee_agrees` (`agree, disagree, not_stated`), `employee_comment`, `signed_on` Datetime, `signed_by_id`, `signed_pdf` + `signed_pdf_name`, `paper_scan` + `paper_scan_name` (Binary, attachment=True); `validated_by_id`, `validated_on`, `late_notified`, `unsigned_notified` Bool. UI computes (depends_context uid): `his_is_employee, his_is_evaluator, his_is_hr, his_can_validate, his_is_hr_admin`.
Methods: `_his_start()`, `action_submit_self()`, `_his_to_manager(skipped=False)`, `action_submit_manager()`, `action_send_validation()`, `action_return_to_manager(reason)`, `action_validate()`, `_his_route()`, `action_sign()`, `action_signed_on_paper()`, `action_print()`, `_his_finish()`, `action_cancel()`, `_his_opinion_user()`, `_his_validator_user()`, `@api.model _cron_his_evaluation(today=None)`.

Lines: `his.hr.evaluation.criterion` (`name` translate, `description` translate, `sequence`, `active`, `managers_only`); `his.hr.evaluation.line` (`evaluation_id` cascade, `criterion_id`, `name` stored copy, `sequence`, `self_rating`, `self_comment`, `manager_rating`, `manager_comment`); `his.hr.evaluation.objective` (`evaluation_id`, `kind` `review/next`, `name`, `measure`, `self_rating`, `manager_rating`, `comment`); `his.hr.evaluation.recommendation` (`evaluation_id`, `kind` `training/coaching/mentoring/mobility/other`, `name`, `theme_id` his.hr.training.theme, `hr_status` `kept/dropped`, `action_id` his.hr.development.action).
Side: `his.hr.evaluation.private` (`evaluation_id` unique, `incentive` `none/financial/recognition`, `incentive_comment`, `renewal` `renew/end/none`, `renewal_comment`, `return_reasons` Text); `his.hr.evaluation.review` (`evaluation_id` unique, `opinion`, `recommendation_notes`); transient `his.hr.evaluation.return` (`evaluation_id`, `reason` required, `action_confirm()`).

---

### Task 1: Module, models, access rules and guards

**Files:** create the module tree above except views/report/i18n content beyond stubs; `tests/common.py`, `tests/test_access.py`. Modify `.github/workflows/ci.yml`.

**Interfaces:** Produces every model/field above, `models/common.py` helpers:
`_his_is_hr_on(env, ev) -> bool` (user in `group_hr_talent` and `ev.employee_id.user_id != env.user`), `_his_can_validate(env, ev) -> bool` ((`group_hr_head` or `group_hr_director`) and not own). Test base `HisEvaluationCase(HisMobilityCase)` with `_campaign(**kw)` (2027 campaign: period 2026-01-01..2026-12-31, deadlines 2027-03-20 / 2027-03-31 / 2027-04-10), `_evaluation(state, employee=None)` (creates in sudo with lines, private, review and the given state), `_staff_user(name, groups)`.

- [ ] **Step 1: Write `tests/test_access.py`**

Tests (each reads as the user after `env.invalidate_all()`):
- `test_employee_reads_own_only_in_self_shared_done`: own eval readable in `self`, `shared`, `done`; `AccessError` on read in `manager`, `hr`, `validation`; other employee's eval never.
- `test_evaluator_not_before_manager`: evaluator gets AccessError in `self`; reads lines in `manager`.
- `test_employee_never_reads_private_or_review`: AccessError on `private_id.renewal` and `review_id.opinion` as employee in `shared`; reading the evaluation form fields incl. `private_id` (display name) succeeds.
- `test_evaluator_reads_private_not_review`.
- `test_head_own_evaluation_hidden_parts`: an evaluation of the HR Manager himself: as head, AccessError on its private and review and on the eval in `manager`; Director reads it.
- `test_payroll_training_read_nothing`: payroll and training users: `search_count` = 0 on evaluations of others.
- `test_admin_reads_shared_done_only`.
- `test_employee_writes_only_self_columns`: in `self`, write `self_rating` ok; write `manager_rating` → AccessError; write `overall_rating` → AccessError; `line.unlink()` → AccessError; write `state` → AccessError.
- `test_evaluator_writes_only_in_manager`: in `manager` writes `manager_rating`, creates a `next` objective and a recommendation; in `hr` the same → AccessError.
- `test_hr_writes_kept_only`: talent writes `hr_status` in `hr`; talent writes `manager_rating` → AccessError; employee writes `hr_status` → AccessError.
- `test_training_recommendation_needs_theme`: create kind training without theme → ValidationError.

- [ ] **Step 2: Implement models, `security/ir.model.access.csv`, `security/security.xml`, guards**

ACL: `base.group_user` r/w on evaluation, criterion line, objective, recommendation, private (create/unlink of objective+recommendation too, guarded in code); r on criterion and campaign; talent r/w/c/u on campaign, evaluation (c/u draft only), criterion, review, private (r only); director r on all + review; admin r on evaluation and lines.
Rules (group rules OR-ed; plus global company rules on campaign and evaluation): evaluation and each line model (domain through `evaluation_id.`):
- `base.group_user`: `['|', '&', ('employee_id.user_id','=',user.id), ('state','in',('self','shared','done')), '&', ('evaluator_id','=',user.id), ('state','not in',('draft','self'))]`
- talent, director: `[('employee_id.user_id','!=',user.id)]`; admin: same + `('state','in',('shared','done'))`.
- private: `base.group_user` evaluator clause only; talent/director not own. review: talent/director not own.
Guards in `create/write/unlink` of each model, field sets per spec section 6 (employee self columns in `self`, `employee_agrees/employee_comment` in `shared`; evaluator manager columns, objectives `next`, recommendations, private incentive/renewal in `manager`; HR `hr_status` + review fields in `hr` (head also `validation`); HR admin `paper_scan*` in `shared`; talent may write `evaluator_id` in `self`/`manager` and create/unlink `draft` evaluations; everything else `env.su` only).
Constraint: recommendation `kind == 'training'` requires `theme_id`.

- [ ] **Step 3: Run** `~/sod-fix/te.sh ev1 $PWD his_hr_evaluation /his_hr_evaluation` → all `test_access` pass, `0 failed`, log shows `TestEvaluationAccess`.
- [ ] **Step 4: Commit** `[ADD] his_hr_evaluation: models, access rules and guards`.

### Task 2: Campaign — prepare, launch, close

**Files:** `models/his_hr_evaluation_campaign.py`, `models/his_hr_evaluation.py` (`_his_start`), `data/criterion_data.xml`, `models/res_config_settings.py`, `tests/test_campaign.py`.

**Interfaces:** Consumes Task 1. Produces `_his_start()` used by `action_launch()` and by a `Start` button on a draft evaluation of a running campaign.

- [ ] **Step 1: Write `tests/test_campaign.py`**
- `test_prepare_eligibility`: employee hired 2026-11-01 (2 months before period end) excluded; hired 2026-09-01 included; employee in probation (`trial_date_end` 2027-04-30) excluded; archived employee excluded.
- `test_prepare_includes_unknown_seniority`: employee without contract date included.
- `test_prepare_twice_adds_missing_only`.
- `test_launch_with_account`: state `self`, evaluator = manager's user, 6 criterion lines (7 when the employee has `child_ids`), one private + one review, employee has activity deadline `self_deadline`.
- `test_launch_without_account`: state `manager`, evaluator activity.
- `test_evaluator_fallbacks`: no manager → head holder; manager user == employee → head holder; employee is head holder without manager → director holder.
- `test_objectives_carried`: previous `done` 2026 evaluation with two `next` objectives → two `review` objectives on 2027.
- `test_one_campaign_per_year` (IntegrityError/ValidationError).
- `test_close_refused_while_open`, `test_close_ok_with_shared_left`.
- `test_counts_for_evaluator`: evaluator reads campaign counts (sudo compute) while evaluations are in `self`.

- [ ] **Step 2: Implement**: eligibility = active employees of the company, first contract date (`_get_first_contract_date()`) empty or `<= period_end - relativedelta(months=N)`, and not (`current_version_id.trial_date_end` >= today); 7 seeded criteria (quality of work, reliability and deadlines, teamwork, communication, initiative, mastery of the job; "People management" `managers_only`), noupdate.
- [ ] **Step 3: Run** te.sh → campaign + access tests pass.
- [ ] **Step 4: Commit** `[ADD] his_hr_evaluation: campaign`.

### Task 3: Flow, routing, cron

**Files:** `models/his_hr_evaluation.py`, `models/his_hr_evaluation_side.py` (return wizard), `models/his_hr_development_action.py`, `data/cron.xml`, `tests/test_flow.py`.

**Interfaces:** Consumes Tasks 1-2. Produces `action_validate()` (multi), `_his_route()`, cron `_cron_his_evaluation(today=None)`.

- [ ] **Step 1: Write `tests/test_flow.py`**
- `test_submit_self_requires_ratings`, `test_submit_closes_employee_activity` (no open activity of the employee after submit; evaluator has one, deadline `manager_deadline`).
- `test_cron_self_deadline`: at 2027-03-21 an unsubmitted eval is `manager`, `self_skipped`.
- `test_submit_manager_requires`: missing overall rating / interview date / a manager rating → UserError; ok → `hr`, task to talent holder.
- `test_opinion_user_fallback`: talent holder evaluated → task goes to head holder.
- `test_send_validation_requires_status`.
- `test_return_to_manager`: reason stored on private `return_reasons`; chatter has no reason text; state `manager`; evaluator task.
- `test_validate_routes`: kept training rec → development action origin `evaluation`, owner HR Training holder, a training need exists; kept coaching → owner evaluator; kept mobility → owner talent holder; dropped → no action; due date validated_on + 3 months; state `shared`; employee task.
- `test_batch_validate_refuses_own`: head validates [other, own] → AccessError, both still `validation`.
- `test_director_validates_head`: head's own eval validated by director.
- `test_cron_late_manager`: day after manager deadline, one task to head holder, not twice.
- `test_change_evaluator_moves_task`: talent sets new evaluator in `manager`; open task now on new user; old evaluator AccessError.

- [ ] **Step 2: Implement** as in spec 5.4 (steps 1-4); validation iterates checks first, then writes (all-or-nothing); `selection_add=[("evaluation", "Annual Evaluation")]` on development action `origin` with `ondelete={"evaluation": "set default"}`.
- [ ] **Step 3: Run** te.sh → all pass.
- [ ] **Step 4: Commit** `[ADD] his_hr_evaluation: flow and routing`.

### Task 4: Signature, PDF, CV line

**Files:** `report/evaluation_report.xml`, `models/his_hr_evaluation.py`, `tests/test_signature.py`.

- [ ] **Step 1: Write tests**
- `test_sign_requires_choice`; `test_sign_in_odoo`: `done`, `signed_pdf` set, `signed_by_id` = employee user, a `hr.resume.line` "Annual evaluation 2027" whose name contains no rating label.
- `test_disagree_tasks_head`.
- `test_pdf_hides_confidential`: rendered HTML (test mode) contains the employee comment and kept recommendation, not the renewal comment nor the HR opinion text.
- `test_paper_path`: admin uploads scan + `action_signed_on_paper` → `done`, `employee_agrees == 'not_stated'`; without scan → UserError; employee cannot call it.
- `test_cron_unsigned`: 10 days after validation, one task to admin holder; employee without account gets the admin task at validation.
- [ ] **Step 2: Implement**: QWeb report `report_annual_evaluation` (employee's language via `his_lang`), print button; `_his_finish()`.
- [ ] **Step 3: Run** te.sh. **Step 4: Commit** `[ADD] his_hr_evaluation: signature and PDF`.

### Task 5: Links (mobility, contract review, To do)

**Files:** `models/links.py`, `models/mail_activity.py`, views inheriting the mobility and contract review forms, `tests/test_links.py`.

- Mobility request: `his_evaluation_id` (m2o), `his_evaluation_rating` (Selection RATINGS), computed in sudo, `groups="his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_director"`.
- Contract review: `his_evaluation_id`, `his_evaluation_rating`, `his_evaluation_renewal` (Selection of the private renewal), `groups="his_hr_dossier.group_hr_head"`.
- Both: latest evaluation of the employee in `shared`/`done` (highest year); empty when the employee's user is the reader.
- `HR_KINDS["his.hr.evaluation"] = _lt("Annual evaluation")` (import-time update of the dict in `his_hr_space.models.mail_activity`).

- [ ] **Step 1: Tests** `test_mobility_shows_latest` (talent sees 2027 rating; manager giving opinion → AccessError on the field), `test_contract_review_renewal` (head sees renewal; payroll AccessError on the field), `test_empty_for_own`, `test_todo_kind` (activity `his_hr_kind` == "Annual evaluation").
- [ ] **Step 2: Implement. Step 3: Run. Step 4: Commit** `[ADD] his_hr_evaluation: links`.

### Task 6: Screens, menus, settings, translations, README

**Files:** `views/his_hr_evaluation_views.xml` (form, list, search, pivot), `views/campaign_views.xml`, `views/side_views.xml` (private, review, return wizard), `views/criterion_views.xml`, `views/res_config_settings_views.xml`, `views/menus.xml`, `i18n/fr.po`, `i18n/ar.po`, `README.md`.

- Menus: HR Files > Talents > "Annual Evaluations" (Campaigns, Evaluations, Criteria) for talent/director/admin; Talents > "My Team's Evaluations" (team manager); My Space > "My Evaluations" (employee).
- Form per spec section 8; buttons visible by the UI computes; criteria editable list with self and manager columns (readonly by state/actor); "Confidential" and "HR Review" buttons.
- [ ] **Step 1:** write views, menus, settings, README (French, same layout as `his_hr_qvp/README.md`).
- [ ] **Step 2:** export terms (`odoo i18n export` on the test db, compare msgids), fill fr.po and ar.po (`~/sod-fix/po2.py`); run te.sh incl. `his_access_base` language test (`/his_hr_evaluation,/his_access_base`, update `his_access_base`) → 0 failed.
- [ ] **Step 3:** render check: seeded local server, screenshots of employee self form, manager form, HR list/pivot, campaign, PDF, in fr and ar, desktop and phone; fix what looks broken.
- [ ] **Step 4: Commit** `[ADD] his_hr_evaluation: screens and translations`.

### Task 7: Verify, review, ship

- [ ] Lint (`~/sod-fix/lint.sh` from the worktree root: ruff check, ruff format --check on the whole repo, pylint-odoo).
- [ ] Full CI replay on a snapshot worktree → `0 failed`.
- [ ] One independent review of the whole branch (opus), fix findings RED→GREEN.
- [ ] Push, PR to main, merge on green `tests`.
- [ ] Staging: `odoo-upgrade his_hr_evaluation --install`, smoke per role (employee, evaluator, talent, head, director, admin) with [FICTIF] data, rolled back or on [FICTIF] accounts.
- [ ] Update memory + HANDOFF.
