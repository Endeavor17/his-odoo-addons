# HR Wave 2 part 2, PR 2: internal mobility (`his_hr_mobility`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new module, `his_hr_mobility`, that runs W2-09:
- mobility requests by type (promotion, transfer, job change);
- Smart Matching of employees to approved positions;
- the Talent study with a seniority check, and both managers' opinions;
- a reasoned refusal that creates a development action, or the Director's decision;
- an amendment signed before the effective date;
- on the effective date, position, version, manager, roles and history updated at once, and the vacated position handed back to the job requests.

**Architecture:** One request model (`his.hr.mobility.request`) with a status field driven by buttons and by a daily cron, plus `his.hr.mobility.opinion` (one per manager asked) and `his.hr.mobility.suggestion` (a stored snapshot of matches per position). Signature reuses Wave 1's `his.hr.acknowledgement` (`_his_request` + `_his_on_acknowledged` callback). The position change reuses `hr.employee.create_version` and `his_access_base`'s `_his_appliquer_roles_du_poste`.

**Tech Stack:** Odoo 19 Community, `hr_skills` / `hr_recruitment_skills`, `his_hr_recruitment`, `his_hr_training` (development actions).

**Spec:** `docs/superpowers/specs/2026-12-02-hr-wave2-part2-talent-design.md`:
- §6.4 (all), §6.2 (roles), §6.6 (mobility settings);
- §3 anti-goals ("old access rights in place", "effect before the amendment is signed", "wait without a deadline");
- §4 rows W2-09 Δ1-Δ7.

Interfaces it relies on (all on main):
- **`his_hr_dossier`:** `res.company._his_hr_user(role)` (`talent`, `head`, `director`), `res.users._his_lang_env()`, `his.hr.acknowledgement._his_request(record, name, report_xmlid, employee)` (fields `state`, `expires_on`, `is_done`), callback `record._his_on_acknowledged(ack)`, `his.hr.document`, groups `group_hr_talent`, `group_hr_head`, `group_hr_director`, `group_hr_team_manager`.
- **`his_hr_leave`:** `group_hr_employee`.
- **`his_hr_recruitment`:**
  - `his.hr.job.request` (`job_id`, `job_title`, `requester_id`, `reason` incl. `replacement`, `decision` incl. `recruit`/`mobility`, `state`, `_his_approve()`, `action_decide()`);
  - `his.hr.salary.grid` (`job_id`, `wage_min`, `wage_max`);
  - `hr.job.his_staff`;
  - param keys `his_hr.director_decision_days`, `his_hr.director_reminder_days`.
- **`his_hr_training`:** `his.hr.development.action` (`employee_id`, `kind`, `name`, `owner_id`, `due_date`, `origin` incl. `mobility`, `theme_id`), `models/common.param(env, key, default)`.
- **`his_access_base`:** `hr.employee._his_appliquer_roles_du_poste()` (called on `job_id` writes only).
- **`hr_skills`:** `current_employee_skill_ids`, `hr.job.current_job_skill_ids` (`skill_id`, `level_progress`), resume type `hr_skills.resume_type_experience`.
- **`hr`:** `create_version(values)` returns the existing version WITHOUT writing when `date_version` is taken; `_get_first_contract_date()`; `job_id`/`department_id`/`wage` live on `hr.version`, `parent_id` on `hr.employee`.

## Rulings (decided without asking; reviewed at the end)

1. **Dependencies:** `his_hr_training`, `hr_recruitment_skills` (already auto-installed with `hr_skills` + `hr_recruitment`).
2. **Settings** (`his_hr.` params, "Internal mobility (to validate)" block):
   - `mobility_min_seniority_months` 12;
   - `mobility_match_threshold` 60;
   - `mobility_study_days` 5, `mobility_opinion_days` 3, `mobility_interest_days` 5 (calendar days);
   - request window on the company: `his_hr_mobility_window_start` / `_end`; empty = open all year.
   - Director deadline and reminder reuse `his_hr.director_decision_days` / `director_reminder_days`.
3. **Request:**
   - **Fields:** `employee_id`, `kind` (promotion/transfer/job_change), `origin` (employee/manager/talent/suggestion/retention), `requester_id`.
   - **Snapshot at submit:** `current_job_id`, `current_department_id`, `current_manager_id`.
   - **Target:** `target_job_id` (required for promotion and job change), `target_department_id` (required for transfer; else defaults from the job's department), `target_manager_id` (computed from the target department's `manager_id`, editable by Talent).
   - **Other:** `motivation`, `wished_date`, `seniority_months` (compute), `matching_score` (compute vs target job), `effective_date`.
   - **Conditions:** `proposed_wage` and `trial_period` — groups Talent, HR head, Director only.
   - **Decision:** `refusal_reason`, `decided_by_id`, `ack_id`, `development_action_id`.
   - **Deadlines:** `due_date` plus flags `reminded`/`escalated`, and `late_alerted`.
4. **Statuses:**
   - **Main path:** `draft` → `study` (submit) → `opinions` (Talent asks) → `proposal` (all opinions in) → `director` (Talent proposes favourably) → `approved` (Director approves; amendment sent) → `signed` (acknowledgement done) → `done` (applied on the effective date).
   - **Suggestion path:** `interest` (a proposal from a suggestion, waiting for the employee) → `study` on accept.
   - **Endings:** `refused` (Talent unfavourable, or Director refuses) and `cancelled`.
   - **Guard:** the status changes only through methods (`write` refuses `state` unless `env.su`), and workflow fields are sudo-only (PR 1 lesson I6).
5. **Who submits:**
   - the employee for themself, `origin` employee;
   - a team manager for a direct report, `origin` manager;
   - Talent for anyone, `origin` talent, at any time.
   - **Window:** employee and manager submissions are refused outside a set window, with its dates in the message.
6. **Study:**
   - On submit: the Talent holder gets an activity, `due_date` = today + study days.
   - `action_ask_opinions()`: if `seniority_months` < minimum, requires `seniority_override_reason` (UserError otherwise). Creates one `his.hr.mobility.opinion` for `current_manager_id.user_id` (role `current`) and one for the target manager's user (role `receiving`), or only one when they are the same user or one is missing. Each gets an activity with `due_date` = today + opinion days.
   - **No managers:** if there is no manager user at all, it goes straight to `proposal`.
7. **Opinions:**
   - `his.hr.mobility.opinion` fields: `request_id`, `role`, `user_id`, `opinion` (favourable/unfavourable), `comment` (required with the opinion), `state` (pending/given), `due_date`, `reminded`, `escalated`.
   - `action_give(opinion, comment)` only by `user_id`.
   - **When all are given:** the request goes to `proposal`, with an activity for Talent.
   - **Late:** reminder at due; next day, escalation to Talent.
   - **Who reads:** each manager reads their own opinion and the request summary (rule on the request: `opinion_ids.user_id = user`). Talent, head and Director read all. The employee never.
8. **Talent proposal:**
   - `action_propose(effective_date, proposed_wage, trial_period)` → `director`. The effective date must be after today. The wage, when the target job has a salary grid, must be inside it unless a note is given.
   - The Director gets an activity due in `director_decision_days`; reminder after `director_reminder_days`.
   - `action_refuse(reason, action_vals)` from study/opinions/proposal/director (Talent; Director at `director`): `refused`, plus a `his.hr.development.action` (origin `mobility`, owner Talent, kind/name/theme/due from the wizard). The employee is told in their language (`message_notify` to their partner).
9. **Director:** `action_approve()` (Director group only) → `approved`. It generates the amendment through `his.hr.acknowledgement._his_request(self, name, "his_hr_mobility.report_mobility_amendment", employee)` and sets `ack.expires_on` = effective date − 1 day (sudo).
10. **Signature:** `_his_on_acknowledged(ack)` → `signed` (only when `ack == ack_id` and the state is `approved`).
11. **Daily cron `_cron_his_mobility(today=None)`:**
    - study, opinion, interest and director deadlines;
    - interest without an answer after the deadline → `cancelled` and Talent told;
    - `signed` with effective date ≤ today → `_his_apply()`;
    - `approved` with effective date ≤ today and not `late_alerted` → activities to Talent and HR head ("not signed: change the date or cancel"), `late_alerted`.
    - `action_change_date(date)` (Talent) re-issues the amendment.
12. **`_his_apply()`:**
    1. `version = employee.create_version({"date_version": effective_date, "job_id", "department_id", "wage"})`, then `version.write(same vals)` (Wave 1 trap).
    2. `employee.write({"parent_id": target_manager_id})` when set.
    3. `employee._his_appliquer_roles_du_poste()`.
    4. Resume line "Promotion: A → B" / "Transfer: …" / "Job change: …" (type experience, `date_start` = effective date).
    5. The signed amendment PDF goes to the employee file (new doc type `doc_type_mobility_amendment`, contract stage, `hr_restricted`, multiple, `employee_visible`).
    6. A draft `his.hr.job.request` for the vacated job (requester = former manager user, else the HR head; reason `replacement`; `job_id` = old job; `job_title` = its name), with an activity to the requester.
    7. State `done`.
13. **Smart Matching:**
    - `his.hr.mobility.suggestion`: `job_id`, `employee_id`, `score`, `matching_skill_ids`, `missing_skill_ids`, `seniority_months`, `state` (suggested/proposed/dismissed); unique (job, employee).
    - `hr.job._his_refresh_suggestions() -> int` (new suggestions). For each active employee not in that job and without an open request on it:
      - score = Σ min(level, 2 × required) over the employee's current skills that the job requires, / Σ required levels × 100 (the `hr_recruitment_skills` formula without the degree);
      - kept when ≥ the threshold, updated when it already exists, dismissed ones left alone.
    - **Triggers:** `his.hr.job.request._his_approve()` (super, then refresh if the job has `his_staff`), and the cron for staff jobs with `no_of_recruitment > 0`.
    - **Talent task:** one activity on the job when new suggestions appear.
    - **No required skills:** a job without them gets none, and `his_no_skills_notice` (Boolean compute) shows the hint.
    - `action_propose()` on a suggestion → request `interest`, origin `suggestion`, and an activity to the employee's user ("Interested in <job>?"). The employee's `action_accept_interest()` → `study`; `action_decline_interest()` → `cancelled` and the suggestion `dismissed`. `action_dismiss()` → `dismissed`.
14. **Access:**
    - Talent and head: full. Director: read all requests and opinions, write via methods only.
    - Manager: requests they requested or are asked about.
    - Employee: their own requests, without the opinions (opinion model rule `user_id = user` for managers; the employee group has no ACL on opinions) and without the conditions (field groups).
    - Suggestions: Talent and head only.
    - The ACL's group rules are added with a `[(1,'=',1)]` rule for Talent, head and Director (PR 1 lesson C1).
15. **Form for managers and employees:** the request form uses only fields without groups, plus the grouped condition fields in a `groups=`-guarded page. A `Form()` test opens it as a manager and as the employee.

## Global Constraints

- **Branch and module:** branch `feature/hr-wave2-part2-pr2` from `origin/main` (`f3f3680`), worktree `.worktrees/hr-w2p2-pr2`, PR against main. `his_hr_mobility` 19.0.1.0.0, LGPL-3, added to CI `MODULES` and `ci_replay.sh`.
- **Conventions:** English source plus `i18n/fr.po`, French ASCII comments, French README. No new `hr.employee` field without `groups=`. Commits by Endeavor, no trailer.
- **Tests:** `HisMobilityCase(HisTrainingCase)`, frozen at 2027-03-09 10:00. Test base `hr7_base` plus `his_hr_training` installed (rebuild `hr8_base`). Scripts as in PR 1.

## Review Focus

1. **An employee reading their own request** sees neither the managers' opinions nor the proposed wage; a manager not asked cannot read it. → Task 2 `test_visibility`.
2. **The effective date arrives before the signature:** nothing changes on the employee; Talent and head are alerted once. → Task 3 `test_unsigned_amendment_blocks_change`.
3. **The effective date applies the change:** the job, department, wage and manager change from that date, the old position's role group disappears from the user and the new one appears. → Task 3 `test_apply_swaps_roles`.
4. **A cron run twice** creates no second version, resume line, job request or suggestion task. → Task 3 `test_apply_idempotent`, Task 4 `test_refresh_idempotent`.
5. **A suggestion for an employee who already holds the job, or already has an open request on it,** is never created. → Task 4 `test_no_self_suggestion`.

---

### Task 1: Module, settings, request model, submission, window
**Files:** `his_hr_mobility/{__init__,__manifest__}.py`, `security/*`, `models/{common,res_company,res_config_settings,his_hr_mobility_request}.py`, `data/his_hr_mobility_params.xml`, `views/{his_hr_mobility_request_views,res_config_settings_views,menus}.xml`, `tests/{common,test_request}.py`, CI list.
**Tests:** `test_employee_submits_own_request` (status `study`, snapshot, Talent activity due +5 d), `test_manager_submits_for_report_only`, `test_window_closed_refused_except_talent`, `test_target_required_by_kind`, `test_seniority_and_matching_computed`, `test_state_only_by_methods`.

### Task 2: Opinions, proposal, refusal with development action, Director decision, visibility
**Files:** `models/his_hr_mobility_opinion.py`, wizards `his_hr_mobility_refuse.py`, `his_hr_mobility_propose.py`, `his_hr_mobility_opinion_give.py` (+ views), rules.
**Tests:**
- `test_seniority_below_minimum_needs_reason`;
- `test_two_opinions_then_proposal` (same manager → one opinion);
- `test_only_author_gives_opinion`;
- `test_opinion_deadline_reminder_then_talent`;
- `test_refusal_creates_development_action_and_notifies`;
- `test_propose_wage_outside_grid_needs_note`;
- `test_director_approves_sends_amendment` (ack expires the day before);
- `test_director_deadline_reminder`;
- `test_visibility`;
- `test_manager_and_employee_open_form`.

### Task 3: Signature, effective date, position change, vacated position
**Files:** `models/his_hr_mobility_request.py` (`_his_on_acknowledged`, `_his_apply`, cron), `report/mobility_reports.xml`, `data/{his_hr_mobility_document_data,his_hr_mobility_cron}.xml`.
**Tests:**
- `test_signature_moves_to_signed`;
- `test_unsigned_amendment_blocks_change`;
- `test_change_date_reissues_amendment`;
- `test_apply_swaps_roles`: positions with distinct catalogue roles (role → group), user loses the old group and gains the new one;
- `test_apply_version_manager_history_document`;
- `test_vacated_position_draft_request`;
- `test_apply_idempotent`.

### Task 4: Smart Matching
**Files:** `models/{his_hr_mobility_suggestion,hr_job,his_hr_job_request}.py`, views (suggestions tab on the job, Talent menu).
**Tests:**
- `test_score_formula` (required A 80, B 60; employee A 80, B 30 → round((80+30)/140×100) = 79);
- `test_threshold_filters`;
- `test_no_self_suggestion`;
- `test_job_request_approval_refreshes_and_tasks_talent`;
- `test_refresh_idempotent`;
- `test_propose_asks_employee_then_study`;
- `test_interest_declined_dismisses`;
- `test_interest_deadline_cancels`;
- `test_job_without_skills_flags_notice`;
- `test_suggestions_hidden_from_manager_and_employee`.

### Task 5: README, translations, access/POS guard, CI replay, final review, PR, staging
- README (French: process, roles, settings table with sources), `i18n/fr.po`, `tests/test_access.py` (grouped fields guard + cashier read), lint, full CI replay.
- One opus reviewer on the branch (Review Focus above + PR 1 lessons); fix Critical/Important RED→GREEN; deferred minors in the PR body.
- Push, PR, merge on green CI; staging `odoo-upgrade his_hr_mobility --install` and smoke on [FICTIF] accounts (Walid Simple requests a transfer, Karim gives an opinion, the Director approves, the amendment is signed on paper, the cron applies it, and the roles are checked).
