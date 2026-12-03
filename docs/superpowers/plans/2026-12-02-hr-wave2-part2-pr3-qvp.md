# HR Wave 2 part 2, PR 3: quality of work life and retention (`his_hr_qvp`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new module, `his_hr_qvp`, that runs W2-10:
- a monthly confidential QVP survey and a monthly manager satisfaction rating;
- team results (traffic light) with a minimum of five respondents, and a restricted Talent view per employee;
- retention signals that open a retention case, an interview with solutions that become development actions;
- a quarterly turnover report (rates and costs) with the director's decision on each proposed action.

**Architecture:** A monthly `his.hr.qvp.campaign` opened, reminded and closed by a daily cron. Each invitation is a `his.hr.qvp.answer` that holds the `survey.user_input` (QVP survey of a new survey type `his_qvp`) and, once answered, its score, colour and intention-to-stay value. Two **global** record rules close QVP `survey.user_input(.line)` to everyone (code reads them in sudo). Manager ratings are `his.hr.qvp.rating` lines. A team snapshot per department and campaign is `his.hr.qvp.team.result`. Retention is `his.hr.retention.case` with signal and solution lines. The quarterly report is a stored snapshot, `his.hr.turnover.report`, with figure lines, cost lines and action lines.

**Tech Stack:** Odoo 19 Community, `survey`, `his_hr_mobility` (development actions, mobility drafts), `his_hr_time` (anomalies), `his_hr_lifecycle` (departures, exit reasons, hirings, follow-ups).

**Spec:** `docs/superpowers/specs/2026-12-02-hr-wave2-part2-talent-design.md`:
- §6.5 (all), §6.2 (roles), §6.6 (QVP settings);
- §3 anti-goals: a manager or colleague reading an individual answer or a person's rating, and a team result under five respondents (Law 18-07);
- §7 access tests.

Interfaces it relies on (all on main):
- **`his_hr_dossier`:** `res.company._his_hr_user(role)` (`talent`, `head`, `director`, `training`), `res.users._his_lang_env()`, groups `group_hr_talent` (implied by `group_hr_head`), `group_hr_director`, `group_hr_team_manager`, `group_hr_training`.
- **`his_hr_leave`:** `group_hr_employee`.
- **`his_hr_training`:**
  - `his.hr.development.action` (`employee_id`, `kind` in training/mentoring/coaching/mobility/other, `name`, `owner_id`, `due_date`, `theme_id`, `origin` in manual/followup/mobility/retention/quarterly, `state` open/done/cancelled);
  - `event.registration.his_cost_share`, `his_employee_id`;
  - `models/common.param(env, key, default)`.
- **`his_hr_mobility`:** `his.hr.mobility.request` (`state`, `decided_on`, `origin` incl. `retention`, `kind`); creation in sudo with `origin`.
- **`his_hr_time`:** `his.hr.time.anomaly` (`employee_id`, `work_date`, `state` incl. `unjustified`, `refused`).
- **`his_hr_lifecycle`:**
  - `his.hr.departure` (`employee_id`, `reason` resignation/contract_end/trial_failed/other, `exit_reason_id`, `effective_date`, `state` incl. `effective`, `closed`);
  - `his.hr.exit.reason` (data `exit_reason_*`);
  - `his.hr.hiring`;
  - `his.hr.followup` (`employee_id`, `hiring_id`).
- **`hr`:** `_get_first_contract_date()`, `_get_version(date)` (`department_id`, `wage`).
- **`survey`:**
  - `survey.survey._create_answer(user=..., partner=...)`;
  - `survey.user_input.scoring_percentage`, `get_start_url()`, `_mark_done()`;
  - `survey.question.answer.answer_score`;
  - `survey_type` selection.

## Rulings (decided without asking; reviewed at the end)

1. **Dependencies:** `his_hr_mobility`, `his_hr_time`. The spec says QVP needs no new Odoo module: `survey` is already installed.
2. **Switches:** two company switches, `his_hr_qvp_enabled` and `his_hr_retention_enabled`, both off. While QVP is off, the cron opens no campaign. While retention is off, no signal is computed. Manual cases and every screen still work.
3. **Settings** (`his_hr.` params, "Quality of work life (to validate)" block):
   - `qvp_send_day` 1, `qvp_reminder_days` 7;
   - `qvp_green` 70, `qvp_red` 50 (score in %);
   - `qvp_min_respondents` 5;
   - `qvp_low_satisfaction` 2;
   - `qvp_anomaly_signal` 3;
   - `qvp_signals_needed` 2;
   - `turnover_bands` "1,3,5" (years);
   - `turnover_replacement_factor`, empty.
4. **Survey:** a data survey `survey_qvp` (`survey_type` = new value `his_qvp`, `access_mode` token, `scoring_type` `scoring_without_answers`). It has a notice in its description, 9 simple-choice questions with answers scored 1-5, and one free comment. `qvp_q_intention` is the "intention to stay" question. Answer score = the survey's `scoring_percentage`. Colour: green ≥ green threshold, red < red threshold, else yellow. Note that all-1 answers give 20 %.
5. **Confidentiality:**
   - Global rules on `survey.user_input` and `survey.user_input.line`: `[('survey_id.survey_type', '!=', 'his_qvp')]`. Every non-sudo read is closed, survey managers included. The core manager rule already lists the types it covers; the global rule is the belt.
   - The respondent answers through the token pages (sudo in core).
   - Talent and the head read the HIS records `his.hr.qvp.answer` (score, colour, intention value, comment). No other group has an ACL on them.
6. **Campaign** (`his.hr.qvp.campaign`, unique company + month):
   - **Fields:** `month` (first day), `state` open/closed, `close_date` (last day of the month), `reminded`.
   - **Open** (cron, on or after the send day of a month without a campaign, QVP on): one answer per active employee with an active user. Excluded: anyone whose first contract date is later than `month` − 1 month (their first month). Each answer has its token input (`partner` = the user's partner).
   - **Invitation:** `message_notify` to the user's partner, with the link. This means email when the partner has an address, inbox otherwise.
   - **Department snapshot:** `department_id` is stored on the answer at open.
   - **Reminder:** after `qvp_reminder_days`, once, to those not done.
   - **Close:** on or after `close_date` → `closed`, then (a) lock ratings, (b) team results, (c) retention signals.
7. **Answer completion:** `survey.user_input._mark_done()` → super, then each linked `his.hr.qvp.answer` (sudo) gets `state` done, `score`, `colour`, `intention` (the `answer_score` of the line on `qvp_q_intention`) and `comment`. Answers after close are kept but not counted (team results are a snapshot).
8. **Manager rating** (`his.hr.qvp.rating`, one per campaign + employee):
   - created at open for each invited employee whose `parent_id.user_id` is set, with `manager_id` = that user;
   - one task per manager: "Rate your team for <month>";
   - `score` (selection 1-5) and `example` (required when a score is set);
   - the manager writes `score` and `example` on their own lines while the campaign is open (`write` refuses otherwise, and other fields always);
   - Talent and the head read all; the employee has no ACL;
   - manager rule `manager_id = user`.
9. **Talent view:** non-stored computed fields on `hr.employee`, each with `groups="his_hr_dossier.group_hr_talent"`:
   - `his_qvp_colour` (last done answer);
   - `his_satisfaction_last`, `his_satisfaction_avg` (this calendar year);
   - `his_anomalies_3m` (unjustified + refused, last 3 months);
   - `his_open_actions` (open development actions);
   - `his_retention_open` (open case).

   A dedicated list view and action "Talent View" under the QVP menu. It is never added to the normal employee form.
10. **Team results** (`his.hr.qvp.team.result`, one per campaign + department, created at close):
    - **Fields:** `invited`, `respondents`, `response_rate`, `enough` (respondents ≥ min), `score` and `colour` (only when `enough`), and `line_ids` (`his.hr.qvp.team.line`: question, average 1-5), only when `enough`.
    - **Readers:** Talent, head, Director. Managers have no ACL.
    - **Red team:** red and `enough` → task to the HR Training holder: "Consider managerial training for <manager>" (department manager).
    - **View:** pivot department × month with the average score, plus a list with colour badges.
11. **Retention signals** at close (retention on), per invited employee, month = campaign month:
    - `qvp_red`: own answer red;
    - `intention_low`: intention 1 or 2;
    - `satisfaction_low`: rating score ≤ low;
    - `anomalies`: unjustified + refused anomalies in the month ≥ setting;
    - `mobility_refused`: a refused mobility request decided in the last 6 months.

    At or above `qvp_signals_needed`, and with no open case: a case with its signal lines, a Talent task, and `message_notify` to the direct manager ("Talent will meet <name>", no signals). Below the threshold, nothing is stored.
12. **Retention case** (`his.hr.retention.case`):
    - **Fields:** `employee_id`, `origin` (signals/manual), `state` open → interviewed → closed, `signal_ids`, `interview_date`, `summary`, `solution_ids`.
    - **Solution lines** (`his.hr.retention.solution`): `kind` in training/mobility/job_change/coaching/other, `description`, `theme_id`, `due_date`, `development_action_id`, `mobility_request_id`.
    - **`action_record_interview()`** (Talent): requires a date, a summary and ≥ 1 solution. Each solution becomes a development action (origin `retention`, owner Talent; kind mapping training→training, coaching→coaching, mobility/job_change→mobility, other→other). Mobility and job change also open a draft mobility request (origin `retention`, kind transfer / job_change). Then `interviewed`, with a task for the head: "Follow the retention actions for <name>".
    - **`action_close()`** (Talent or head): allowed only when every linked action is done or cancelled.
    - **Access:** Talent and head only.
13. **Follow-up gaps:** a button "Add Development Action" on the `his.hr.followup` form (Talent group). It opens a new development action with `default_employee_id` and `default_origin` = `followup`.
14. **Turnover report** (`his.hr.turnover.report`, unique company + year + quarter, a snapshot):
    - **When:** the cron generates the previous quarter on day 1 to 5 after the quarter ends, if missing; `action_generate(year, quarter)` lets Talent or the head generate a past quarter.
    - **Headcount at a date:** employees (archived included) with first contract date ≤ date and no departure in state effective/closed with effective date < date. Department at a date: `_get_version(date).department_id`.
    - **Figures:** start, end, average = (start + end) / 2; departures = departure records effective/closed with effective date in the quarter.
    - **Breakdown lines** (`his.hr.turnover.line`: `dimension` in reason/exit_reason/department/manager/band/year, `label`, `departures`, `headcount`, `rate`). Rate = departures / average headcount × 100, overall and per department, manager (`parent_id`) and seniority band (from first contract to the effective date). Reasons and exit reasons get counts only.
    - **Q4:** also `year` lines (departures over the year, average of 1 January and 31 December headcounts).
    - **Cost lines** (`his.hr.turnover.cost`, one per departure):
      - `training_cost` = Σ `his_cost_share` of the person's registrations in the 24 months before the effective date;
      - `recruitment_cost` = Σ `his_recruitment_cost` of hirings whose `his_replaced_employee_id` is that employee (two new fields on `his.hr.hiring`, `groups="hr.group_hr_user"`);
      - `replacement_estimate` = wage at the effective date × factor, only when the factor is set; `total`.
    - `factor_missing` (Boolean) prints "Replacement estimate left out: set the factor".
    - **Delivery:** a PDF is attached, with a task and `message_notify` to the head and the Director.
    - **Action lines** (`his.hr.turnover.action`: `description`, `owner_id`, `due_date`, `employee_id`, `state` proposed/accepted/rejected/done, `development_action_id`): Talent writes them. The Director runs `action_accept` / `action_reject`. An accepted line with an employee creates a development action (origin `quarterly`). Talent or the head marks it done.
    - **Readers:** Talent, head, Director (actions: Director via buttons only).
15. **Exit reason:** data `exit_reason_qvp` "Quality of work life" (sequence 45) in this module.
16. **Cron:** one daily cron `_cron_his_qvp(today=None)` on the campaign model. It opens, reminds and closes campaigns, then generates the turnover report. Every step runs in a savepoint and logs its error.

## Global Constraints

- **Branch and module:** branch `feature/hr-wave2-part2-pr3` from `origin/main` after PR #99, worktree `.worktrees/hr-w2p2-pr3`, PR against main. `his_hr_qvp` 19.0.1.0.0, LGPL-3, added to CI `MODULES` and `ci_replay.sh`.
- **Conventions:** English source plus `i18n/fr.po`, French ASCII comments, French README with a settings table and sources. Every new `hr.employee` field has `groups=`. Commits by Endeavor, no trailer. Status changes go through methods only (`write` refuses `state` unless `env.su`).
- **Tests:** `HisQvpCase(HisMobilityCase)`, frozen at 2027-03-09 10:00. Test base `hr9_base` = `hr8_base` + `his_hr_mobility`. Scripts as in PR 2.

## Review Focus

1. **A survey manager, a recruitment or training survey user, or a team manager reads a QVP `survey.user_input` or line.** Nothing comes back. → Task 1 `test_qvp_inputs_closed_to_survey_staff`.
2. **A department with 4 respondents (out of 10 invited).** No score, no colour and no question lines anywhere; the Director reads the team result but not an answer. → Task 3 `test_under_minimum_shows_nothing`.
3. **An employee reads their own rating or the manager reads another manager's line, or a line after the close.** Refused. → Task 2 `test_rating_access_and_lock`.
4. **Two closes (cron twice) or a case already open.** No second team result, case or task. → Task 3 `test_close_idempotent`, Task 4 `test_no_second_case`.
5. **A quarter with a departure and the factor empty.** The replacement part is left out and flagged, and rates match the hand-computed value. → Task 5 `test_turnover_known_dataset`.

---

### Task 1: Module, switches, survey, campaign, answers, confidentiality
**Files:** `his_hr_qvp/{__init__,__manifest__}.py`, `security/*`, `models/{res_company,res_config_settings,survey_survey,survey_user_input,his_hr_qvp_campaign,his_hr_qvp_answer}.py`, `data/{his_hr_qvp_params,survey_qvp,his_hr_qvp_cron}.xml`, `views/{his_hr_qvp_campaign_views,res_config_settings_views,menus}.xml`, `tests/{common,test_campaign}.py`, CI list.
**Interfaces:**
- `campaign._his_open()`, `campaign._his_close()`, `Campaign._cron_his_qvp(today=None)`;
- `answer.colour` in green/yellow/red, `answer.intention` Integer.

**Tests:**
- `test_switch_off_sends_nothing`;
- `test_open_invites_except_newcomers` (one answer per account holder, newcomer of February 2027 excluded, notification posted);
- `test_answer_scores_and_colour` (simulate answers: all 5 → 100 green; all 3 → 60 yellow; intention = 2 stored);
- `test_reminder_once_then_close`;
- `test_qvp_inputs_closed_to_survey_staff` (survey manager, survey user, training user, team manager: `search` on QVP inputs and lines is empty; Talent reads `his.hr.qvp.answer`, the manager gets an AccessError on it).

### Task 2: Manager satisfaction and Talent view
**Files:** `models/{his_hr_qvp_rating,hr_employee}.py`, views (manager grid "Rate My Team", Talent View list), rules.
**Tests:**
- `test_ratings_created_with_manager_task`;
- `test_example_required_with_score`;
- `test_rating_access_and_lock` (employee no access; other manager empty search; own line writable while open; UserError after close; manager cannot write `employee_id`);
- `test_talent_view_figures` (last colour, last and year-average satisfaction, 3 anomalies, 1 open action);
- `test_talent_view_fields_hidden` (`hr.employee` read of `his_qvp_colour` as the manager → AccessError).

### Task 3: Team results
**Files:** `models/his_hr_qvp_team_result.py`, views (traffic light pivot + list), rules.
**Tests:**
- `test_team_result_enough` (5 respondents: score, colour, 10 question lines);
- `test_under_minimum_shows_nothing`;
- `test_red_team_tasks_training`;
- `test_close_idempotent`;
- `test_director_reads_results_not_answers`.

### Task 4: Retention signals, cases, follow-up gaps
**Files:** `models/{his_hr_retention_case,his_hr_followup}.py`, `views/his_hr_retention_case_views.xml`, followup form inherit, `data/exit_reason_data.xml`.
**Tests:**
- `test_signals_open_case_and_inform_manager` (red + intention 2 → case with 2 signals, Talent task, manager message without the words "red"/"intention");
- `test_below_threshold_no_case`;
- `test_retention_off_no_signals`;
- `test_no_second_case`;
- `test_interview_solutions_create_actions_and_mobility_draft`;
- `test_close_needs_actions_done`;
- `test_manual_case_switch_off`;
- `test_manager_cannot_read_case`;
- `test_followup_gap_action`.

### Task 5: Quarterly turnover
**Files:** `models/{his_hr_turnover_report,his_hr_hiring}.py`, `report/turnover_report.xml`, views, rules.
**Tests:**
- `test_turnover_known_dataset`. The data set: 10 employees on 1 January 2027, one resignation on 2027-02-15 (exit reason QVP), one hire on 2027-03-01. Expected: start 10, end 10, average 10, rate 10.0, the band of the leaver, and cost parts with training 30 000, recruitment 50 000, replacement left out and flagged.
- `test_factor_set_adds_replacement`;
- `test_generated_once_by_cron`;
- `test_q4_year_lines`;
- `test_director_accepts_action_creates_development_action`;
- `test_manager_cannot_read_report`.

### Task 6: README, translations, access/POS guard, CI replay, final review, PR, staging
- README (French: process, roles, settings table with sources, Law 18-07 note on the switches), `i18n/fr.po`, `tests/test_access.py` (grouped `hr.employee` fields + cashier read), lint, full CI replay.
- One opus reviewer on the branch (Review Focus above + PR 1/PR 2 lessons); fix Critical/Important RED→GREEN; deferred minors in the PR body.
- Push, PR, merge on green CI. Then on staging: `odoo-upgrade his_hr_qvp --install`, and a smoke on [FICTIF] accounts with the switches left **off** in the end:
  - QVP switched on temporarily, a campaign opened for [FICTIF] users only (manual `_his_open` on a filtered set), Walid answers, Karim rates;
  - close, team result under 5 shows nothing;
  - a manual retention case;
  - Q4 2026 turnover report generated.
