# Overtime TO-BE + turnstile relay Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Connect the ZKBioSecurity turnstiles to Odoo and implement the overtime TO-BE 02a (request), 02b (weekly matching and counterpart) and 02c (recovery) for every HIS department.

**Architecture:** A stdlib Python relay in `tools/zk_relay/` reads the ZKBioSecurity database on its own server and pushes rows to the existing `his.hr.punch.his_import_rows` over the JSON-2 API. In Odoo, `his_hr_time` keeps owning the overtime request and gains a per-employee week record that drives the native `hr.attendance.overtime.line` statuses; recovery is an HIS leave type with allocations; `his_hr_pay` pays `manual_duration - his_recovered_hours` and the unused-recovery items.

**Tech Stack:** Odoo 19 CE (`hr_attendance` overtime rulesets, `hr_holidays`), Python 3.12 stdlib, PostgreSQL `psql` client (ZKBioSecurity side).

**Spec:** `docs/superpowers/specs/2026-12-19-hr-overtime-design.md` (section 10 wins over 5.2/5.3 where they differ).

## Global Constraints

- Four PRs, each branched from the **latest `main`** after the previous one is merged (never stacked): `feature/hr-overtime-relay`, `feature/hr-overtime-request`, `feature/hr-overtime-week`, `feature/hr-overtime-recovery`. Work in `.worktrees/overtime` (re-pointed to each new branch).
- A parallel session works on `his_mascot`: message it before every merge (a merge redeploys staging) and before any staging command.
- UI source in English, every new term in `i18n/fr.po` **and** `i18n/ar.po` of the module (append, never regenerate whole files). Python comments in French, unaccented ASCII.
- Every open value is an `ir.config_parameter` `his_hr.<key>` seeded in `his_hr_time/data/his_hr_time_params.xml` (noupdate) and exposed in Settings > Attendance block, label ending "(to validate)" in the README table. Read with `self.env["hr.leave"]._his_param(key, default)` (int) — add a float twin only if needed.
- Keys and defaults: `overtime_notice_hours` 24, `overtime_daily_max_hours` 12, `overtime_weekly_max_hours` 8, `overtime_monthly_max_hours` 0 (off), `overtime_decision_lead_hours` 4, `overtime_deviation_hours` 48, `overtime_weekly_validation` 1, `overtime_recurring_months` 3, `recovery_plan_days` 15, `recovery_take_days` 30, `recovery_reminder_days` 7.
- Week = Monday-Sunday everywhere (same week as the native 40 h rule). Tolerance stays `HIS_PREAPPROVAL_TOLERANCE_HOURS = 0.25`.
- Roles: decider = `his_hr_dossier.group_hr_head` (DRH); Executive Director (`group_hr_director`) decides when the request was submitted by an HR Manager, or the employee is an HR Manager or Attendance Officer. Nobody decides their own. Task recipients via `company._his_hr_user("head" | "director" | "attendance")`.
- Locked pay months stay untouchable: every write to overtime lines goes through `employee._his_check_time_decision()` and `with_context(his_overtime_recompute=False)` as `_his_apply` does today.
- Module versions: `his_hr_time` 19.0.1.1.0 (PR 1), 19.0.1.2.0 (PR 2), 19.0.1.3.0 (PR 3); `his_hr_pay` 19.0.1.1.0 (PR 2), 19.0.1.2.0 (PR 3).
- No server address, hostname or secret in the repo (relay config is an example file only).
- Tests: `~/sod-fix/t.sh ot <worktree> <modules> <tags>` (container name `sod-ot`, never reuse the mascot session's names); full CI replay `~/sod-fix/ci.sh ot <snapshot worktree>` once per PR before pushing; lint `~/sod-fix/lint.sh` from the worktree root.

## Review Focus

1. A line recreated by the native `_update_overtime` after the week is validated (late punch import, HR attendance edit) must come back with the same approved/recovered split, not "to approve". → test `test_validated_week_survives_attendance_rewrite` (Task 2.2).
2. A week validated in a month already locked/exported must refuse, not silently rewrite paid lines. → test `test_validate_week_in_locked_month_refused` (Task 2.2).
3. An emergency recorded over the daily/weekly caps is accepted (it already happened) and flagged, never rejected. → test `test_emergency_over_cap_accepted_and_flagged` (Task 1.2).
4. A manager recording paper consent for an employee who **has** an Odoo account is refused (the employee must agree himself). → test `test_paper_consent_only_without_account` (Task 1.3).
5. The relay run twice over the same days creates nothing the second time, and a ZKBioSecurity row with an empty badge number is skipped, not sent. → tests `test_rerun_is_idempotent_payload`, `test_empty_pin_skipped` (Task 0.1).

---

## PR 0 — turnstile relay (`feature/hr-overtime-relay`)

### Task 0.1: relay script

**Files:**
- Create: `tools/zk_relay/zk_relay.py`, `tools/zk_relay/zk_relay.example.ini`, `tools/zk_relay/README.md`, `tools/zk_relay/test_zk_relay.py`
- Modify: `.github/workflows/ci.yml` (lint job: add step `python -m unittest discover -s tools/zk_relay -p "test_*.py"`)

**Interfaces:**
- Produces: CLI `python zk_relay.py --config zk_relay.ini [--dry-run]`; exit 0 on success, 1 on any failure.
- Functions: `load_config(path) -> configparser.ConfigParser`; `read_events(cfg, since: datetime) -> list[list[str]]` (runs `cfg["db"]["psql"]` with `-A -t -F '\t' -v since=...`, password via `PGPASSWORD`, query from `cfg["db"]["query"]`); `to_rows(cfg, events) -> list[dict]` (keys `personnel_id`, `timestamp` "YYYY-MM-DD HH:MM:SS", `device`, `direction` "in"/"out"/""; skips empty pin; maps the state column through `in_states`/`out_states` lists); `push(cfg, rows) -> dict` (POST `{url}/json/2/his.hr.punch/his_import_rows`, headers `Authorization: bearer <api_key>`, `X-Odoo-Database: <db>`, body `{"rows": chunk}`, chunks of `chunk_size` default 1000; sums the returned `created/duplicates/unmatched/invalid/own`).
- Example ini sections `[db]` (psql, host 127.0.0.1, port, dbname, user, password, query, in_states, out_states), `[odoo]` (url, db, api_key, chunk_size), `[run]` (lookback_days 3, log_file). Default query, marked "to verify on the server":
  `SELECT pin, to_char(event_time,'YYYY-MM-DD HH24:MI:SS'), coalesce(reader_name, dev_alias, ''), coalesce(reader_state::text, '') FROM acc_transaction WHERE event_time >= :'since' AND event_no = 0 AND coalesce(pin,'') <> '' ORDER BY event_time`

- [ ] **Step 1: tests (unittest, `subprocess.run` and `urllib.request.urlopen` patched)**: `test_to_rows_maps_direction` (state "0" → "in", "1" → "out", "7" → ""), `test_empty_pin_skipped`, `test_push_chunks_and_sums` (2 500 rows, chunk 1000 → 3 POSTs, totals summed, headers present), `test_rerun_is_idempotent_payload` (same events twice → identical payloads; idempotence itself is Odoo's), `test_dry_run_does_not_post`, `test_http_error_exit_1`, `test_psql_failure_exit_1`.
- [ ] **Step 2: run** `python -m unittest discover -s tools/zk_relay -p "test_*.py"` → FAIL (module missing).
- [ ] **Step 3: implement** `zk_relay.py` (stdlib only; log to `log_file` with `logging.handlers.RotatingFileHandler`, one summary line per run).
- [ ] **Step 4: run** the tests → PASS; `ruff check tools/zk_relay && ruff format --check tools/zk_relay` → clean.
- [ ] **Step 5: end-to-end against a local Odoo** (`~/sod-fix` bench, base with his_hr_time): create a service user with group `his_hr_time.group_hr_time_feed` and an API key, point the relay at a fake psql (a shell script printing 3 tab-separated rows) → `created: 3`, rerun → `duplicates: 3`. If JSON-2 rejects the call, switch to `/json/2/` body shape it documents and fix the test.
- [ ] **Step 6: README** (French): what it does, installation on the ZKBioSecurity server (read-only DB role `zk_relay` with `GRANT SELECT ON acc_transaction`, scheduled task every 15 min, config file readable by the task account only), the "to verify on the server" checklist (OS, engine, table/columns, event codes, pin vs `his_zk_personnel_id`), dry run first, target = prod when live, no real badge data on staging without the user's OK, the ZK ID matching one-off.
- [ ] **Step 7: commit (with the spec and this plan), push, PR, CI green, message the mascot session, merge.** No staging step (nothing in Odoo changes).

---

## PR 1 — request and authorisation, 02a (`feature/hr-overtime-request`)

### Task 1.1: reasons, new request fields, settings

**Files:**
- Create: `his_hr_time/models/his_hr_overtime_reason.py`, `his_hr_time/data/his_hr_overtime_reason_data.xml`
- Modify: `his_hr_time/models/his_hr_overtime_request.py`, `his_hr_time/models/res_config_settings.py`, `his_hr_time/data/his_hr_time_params.xml`, `his_hr_time/views/his_hr_overtime_request_views.xml`, `his_hr_time/views/res_config_settings_views.xml`, `his_hr_time/views/menus.xml` (Reasons under Configuration, HR admin), `his_hr_time/security/ir.model.access.csv`, `his_hr_time/__manifest__.py`, `his_hr_time/models/__init__.py`
- Test: `his_hr_time/tests/test_overtime.py`

**Interfaces:**
- Produces: model `his.hr.overtime.reason` (`name` translate, `sequence`, `active`); read for team managers, attendance, admin, director, employees; write for admin.
- Request fields: `reason_id` M2o (required in the view; `create` raises `ValidationError` if missing), `reason` relabelled "Comment" and optional, `time_start` Float (hour of day, `float_time` widget, required, default 8.0), `planned_start` Datetime computed stored (date + time_start in the employee's tz, UTC naive), `counterpart` Selection `[("pay", "Paid at Increased Rate"), ("recovery", "Recovery Time Off")]` default `"pay"` tracking, `recovery_date` Date, `consent` Selection `[("agreed", "Agreed"), ("declined", "Declined")]` readonly tracking, `consent_paper` Boolean readonly, `to_regularise` Boolean readonly, `regularisation` Selection `[("regularised", "Regularised"), ("refused", "Refused (hours kept)")]` readonly, `escalated` Boolean readonly, `over_cap` Boolean readonly, `his_recovers` Boolean computed stored = `counterpart == "recovery" and consent == "agreed"`.
- Seeded reasons (noupdate, "to validate", replace when policy §2.3 arrives): "Exams and academic events", "Replacing an absent colleague", "Urgent repair or cleaning", "Event or reception", "Seasonal peak (enrolment, closing)".
- Removes: `his_hr.overtime_hr_threshold_hours` param record, its settings field, `_his_month_hours` threshold branch.

- [ ] **Step 1: tests**: `test_reason_required` (create without `reason_id` → ValidationError), `test_planned_start_in_employee_tz` (2027-03-13, 8.0, Africa/Algiers → `planned_start` = 2027-03-13 07:00 UTC), `test_recovery_date_after_week` (counterpart recovery, date 2027-03-13, recovery_date 2027-03-14 (Sunday, same week) → ValidationError; 2027-03-15 → OK). Update `_request()` helper to pass `reason_id` and `time_start`.
- [ ] **Step 2: run** `t.sh ot $PWD his_hr_time /his_hr_time` → new tests FAIL.
- [ ] **Step 3: implement** fields, reason model, data, ACL, settings fields for every key of Global Constraints, params, views (form: reason, start, hours, counterpart, recovery date visible if recovery, consent block readonly; list: planned_start, reason, counterpart, state).
- [ ] **Step 4: run** → PASS. **Step 5: commit.**

### Task 1.2: checks, DRH decision, emergency regularisation, escalation

**Files:**
- Modify: `his_hr_time/models/his_hr_overtime_request.py`, `his_hr_time/data/his_hr_time_cron.xml`, `his_hr_time/views/his_hr_overtime_request_views.xml`
- Test: `his_hr_time/tests/test_overtime.py`

**Interfaces:**
- `_his_check_caps(self)` raises `ValidationError` for **planned** requests: `planned_start < now + notice_hours`; scheduled hours of that day (employee calendar, `_his_working_hours_on(day)` helper on `hr.employee` returning float) + hours > `daily_max`; sum of waiting+approved request hours of the Mon-Sun week > `weekly_max`; monthly sum > `monthly_max` when > 0. For **emergency**: same computation, never raises, sets `over_cap = True` and says so in the DRH activity summary.
- `_his_decider(self) -> str` returns `"director"` when `requested_by_id` is in `group_hr_head`, or the employee's user is in `group_hr_head` or `group_hr_attendance`; else `"head"`.
- `create`: planned → `state = "waiting"`, activity to `company._his_hr_user(decider)` (deadline = planned_start date); emergency → `state = "approved"`, `to_regularise = True`, `_his_apply()` (unchanged matching hook until PR 2), activity "regularise by next working morning" to the decider.
- `action_his_approve` / `action_his_refuse` (refusal reason: required `refusal_reason` Text written by a small wizard or a required field shown in the form before the button — builder's call): allowed only for the decider group of that request; only on `waiting`. `action_his_regularise` / `action_his_refuse_emergency`: only on `to_regularise`; refuse keeps `state = "approved"`, sets `regularisation = "refused"`, posts a message and an activity to the requesting manager. All clear the decider's activities.
- `_cron_his_escalate()` (hourly cron "HR Files: overtime requests to escalate"): `waiting`, not `escalated`, `planned_start - lead_hours <= now` → activity to `_his_hr_user("director")`, `escalated = True`.

- [ ] **Step 1: tests** (replace `test_preapproved_overtime_auto_approved`, `test_hr_manager_approves_above_threshold`; keep the self/team/access tests): `test_planned_waits_for_hr_manager` (state waiting, activity user = head_user), `test_manager_cannot_decide`, `test_head_approves_then_matching` (approve → Saturday lines approved as today), `test_notice_24h_blocks`, `test_daily_cap_blocks` (Tuesday, 8 h scheduled + 5 h → error; + 4 h OK), `test_weekly_cap_blocks` (5 + 4 h same week → second raises), `test_monthly_cap_off_by_default_then_on`, `test_emergency_over_cap_accepted_and_flagged`, `test_emergency_regularised_by_head`, `test_refused_emergency_keeps_hours` (lines still approved after refusal, manager has an activity), `test_officer_request_goes_to_director`, `test_head_submitted_request_goes_to_director`, `test_escalation_before_start` (freeze to 3 h before → director activity, `escalated` set, second cron run adds nothing).
- [ ] **Step 2: run** → FAIL. **Step 3: implement.** **Step 4: run** → PASS (whole `his_hr_time` tag, old tests adapted). **Step 5: commit.**

### Task 1.3: employee notification and consent, recurring reason alert, reporting

**Files:**
- Modify: `his_hr_time/models/his_hr_overtime_request.py`, `his_hr_time/models/his_hr_time_alert.py`, `his_hr_time/security/ir.model.access.csv`, `his_hr_time/security/his_hr_time_security.xml`, `his_hr_time/views/his_hr_overtime_request_views.xml`, `his_hr_time/views/menus.xml`, `his_hr_time/README.md`, `his_hr_time/i18n/fr.po`, `his_hr_time/i18n/ar.po`
- Test: `his_hr_time/tests/test_overtime.py`, `his_hr_time/tests/test_shifts_and_counters.py`

**Interfaces:**
- On approval (and on emergency creation): `message_post` to the employee's partner (date, start, hours, counterpart); if `counterpart == "recovery"` and the employee has a user, an activity "Agree or decline the recovery" to that user.
- `action_his_agree()` / `action_his_decline()`: the employee's own user, or the manager (`parent_id.user_id`) with `consent_paper = True` **only when the employee has no user** (else `AccessError`). Decline sets `consent = "declined"` and `counterpart = "pay"` (tracked). Only on approved requests, only while `consent` is empty.
- Employee read access: ACL read for `his_hr_leave.group_hr_employee` + rule `[('employee_id.user_id', '=', user.id)]`; menu "My Overtime" in the leave self-service next to "My Attendance Anomalies".
- Alert kind `("recurring_reason", "Recurring Overtime Reason")`, new alert fields `department_id`, `overtime_reason_id`; `_cron_his_monthly` adds: for each (department, reason) with approved requests in each of the last `overtime_recurring_months` full months → one alert per month and pair, activity to `_his_hr_user("director")`. Director reads these alerts (rule on kind).
- Reporting (G4): `pivot,graph` added to the request action (measures hours; rows `employee_id.department_id` via a stored related `department_id` on the request, columns `reason_id`, `planned_start:month`).

- [ ] **Step 1: tests**: `test_employee_agrees_recovery`, `test_employee_declines_switches_to_pay`, `test_paper_consent_only_without_account`, `test_other_employee_cannot_agree`, `test_employee_reads_only_own_requests`, `test_recurring_reason_alert` (3 months of the same reason in one department → 1 alert to director; rerun → still 1), `test_no_alert_when_month_missing`.
- [ ] **Step 2: run** → FAIL. **Step 3: implement**, README section "Heures supplémentaires" rewritten (who decides, caps, consent, settings table rows). fr.po + ar.po terms. **Step 4: run** module tests → PASS, then full CI replay → green. **Step 5: commit.**
- [ ] **Step 6: independent review of the PR** (fable, high effort; access rules and pay amounts first), fix findings test-first; then push, PR, CI green, message the mascot session, merge; after the staging redeploy, rolled-back smoke** on staging (`odoo shell`, `env.cr.rollback()`): a fictitious manager's planned request waits for the HR Manager, approve, consent by paper for an account-less worker, caps refuse a 13 h day.

---

## PR 2 — weekly matching, deviations, validation, counterpart, 02b (`feature/hr-overtime-week`)

### Task 2.1: week record and deviations

**Files:**
- Create: `his_hr_time/models/his_hr_overtime_week.py`, `his_hr_time/views/his_hr_overtime_week_views.xml`
- Modify: `his_hr_time/models/hr_attendance_overtime_line.py`, `his_hr_time/data/his_hr_time_cron.xml`, `his_hr_time/security/*`, `his_hr_time/views/menus.xml`, `his_hr_time/models/__init__.py`, `his_hr_time/__manifest__.py`
- Test: `his_hr_time/tests/test_overtime_week.py` (new, add to `tests/__init__.py`)

**Interfaces:**
- Model `his.hr.overtime.week`: `employee_id`, `company_id` (related stored), `week_start` Date (a Monday), unique (employee, week_start); `approved_hours` computed (sum of approved request hours of the week), `worked_hours` computed (sum `duration` of the week's lines), `deviation_hours` = max(0, worked − approved − 0.25); `deviation_state` Selection `none/to_answer/justified/rejected/escalated`, `deviation_comment` Text, `deviation_deadline` Datetime; `state` Selection `open/validated`; stored at validation: `allowed_hours`, `recovery_hours`, `rest_credit_hours` Float.
- `_cron_his_weeks(today=None)` (daily 06:00, acts on Mondays and catches up missed weeks): for the previous week, every employee with overtime lines or approved requests → create/refresh the week; `deviation_hours > 0` → `to_answer`, deadline now + `overtime_deviation_hours`, activity to `employee.parent_id.user_id` (no manager user → `escalated` + activity to `_his_hr_user("head")`).
- `action_his_justify()` (requires `deviation_comment`) / `action_his_reject()`: the employee's manager (child_of, not self) while `to_answer`; the decider (head/director as in PR 1 `_his_decider` logic on the employee) while `to_answer` or `escalated`.
- `_cron_his_deviation_deadline()` (hourly): `to_answer` past deadline → `escalated`, activity to the decider.
- `hr.attendance.overtime.line`: `_his_apply_preapproval` **removed**; lines stay `to_approve` until their week is validated. New stored `his_recovered_hours` Float default 0.
- Week list for HR (grouped by `week_start`, filters "To validate", "Deviations"), and for managers ("Deviations of my team").

- [ ] **Step 1: tests**: `test_week_created_monday_with_deviation` (4 h approved, 6 h worked → deviation 2 h, manager activity), `test_week_without_deviation` (4/4 → `none`), `test_unrequested_hours_are_deviation` (0 approved, 3 worked), `test_approved_not_worked_no_deviation`, `test_manager_justifies_within_deadline`, `test_deviation_escalates_after_48h`, `test_manager_cannot_justify_own_week`, `test_cron_idempotent`.
- [ ] **Step 2: run** → FAIL. **Step 3: implement.** **Step 4: run** → PASS. **Step 5: commit.**

### Task 2.2: validation, line filling, counterpart split, automatic mode

**Files:**
- Modify: `his_hr_time/models/his_hr_overtime_week.py`, `his_hr_time/models/hr_attendance_overtime_line.py`, `his_hr_time/models/his_hr_overtime_request.py` (`_his_apply` now refreshes the week instead of pre-approving)
- Test: `his_hr_time/tests/test_overtime_week.py`, adapt `his_hr_time/tests/test_overtime.py`

**Interfaces:**
- `action_his_validate()` multi-record: decider per week (head, or director per `_his_decider`); refuses weeks in `to_answer`/`escalated`; computes `allowed_hours = approved_hours + (deviation_hours if justified else 0)`, `recovery_hours = min(sum hours of the week's approved requests with his_recovers, approved hours of ×1.5 lines)`, `rest_credit_hours = approved hours of lines with amount_rate >= 2`; then `_his_apply_to_lines()`; `state = "validated"`; calls the hook `self._his_after_validate()` (empty here, PR 3 fills it).
- `_his_apply_to_lines(self)`: the week's lines in `(date, time_start)` order; running total vs `allowed_hours`: fully inside → `status approved`, `manual_duration = duration`; crossing → approved with `manual_duration` = covered part; beyond → `refused`. Then `his_recovered_hours` on approved ×1.5 lines in date order until `recovery_hours` is used. Writes under sudo with `his_overtime_recompute=False`, after `employee._his_check_time_decision()`.
- `hr.attendance.overtime.line.create`: for lines whose (employee, week) has a validated week → `week._his_apply_to_lines()` (replaces the old pre-approval replay).
- `_cron_his_auto_validate()` (nightly): when `overtime_weekly_validation` is 0, validates open weeks whose `deviation_state` is `none`, `justified` or `rejected` (as superuser, decider check skipped).

- [ ] **Step 1: tests**: `test_validate_full_coverage`, `test_validate_partial_line` (4 approved, one 6 h line → approved, `manual_duration` 4), `test_rejected_deviation_keeps_approved_hours`, `test_justified_deviation_adds_hours`, `test_recovery_split` (4 h Recovery agreed + 2 h Pay, 6 h worked ×1.5 → `his_recovered_hours` total 4), `test_declined_consent_paid`, `test_rest_day_paid_and_credited` (Saturday ×2 line 4 h, request counterpart pay → approved, `rest_credit_hours` 4, `his_recovered_hours` 0), `test_validated_week_survives_attendance_rewrite` (validate, then edit the attendance check-out by 1 min → recreated lines carry the same split), `test_validate_week_in_locked_month_refused`, `test_validation_blocked_while_deviation_open`, `test_director_validates_officer_week`, `test_auto_validation_mode`.
- [ ] **Step 2: run** → FAIL. **Step 3: implement.** **Step 4: run** `his_hr_time` → PASS. **Step 5: commit.**

### Task 2.3: pay sheet and reporting

**Files:**
- Modify: `his_hr_pay/models/hr_employee.py` (overtime quantities), `his_hr_pay/__manifest__.py`, `his_hr_time/views/his_hr_overtime_week_views.xml` (pivot/graph on lines: stored related `his_department_id` on the line), `his_hr_time/README.md`, `his_hr_pay/README.md`, both modules' `fr.po`/`ar.po`
- Test: `his_hr_pay/tests/test_sheet.py`

**Interfaces:**
- Sheet quantity for an approved line = `manual_duration - his_recovered_hours` (skip when ≤ 0). The "overtime to approve" issue now also lists open weeks of the month (kind `overtime`, description "Week of <date> not validated").

- [ ] **Step 1: tests**: `test_recovered_hours_not_paid`, `test_partial_line_paid_on_covered_part`, `test_open_week_flagged_on_sheet`; existing `test_recovered_overtime_not_paid` kept green.
- [ ] **Step 2: run** `t.sh ot $PWD his_hr_time,his_hr_pay /his_hr_time,/his_hr_pay` → FAIL. **Step 3: implement.** **Step 4: run** → PASS; full CI replay → green. **Step 5: commit.**
- [ ] **Step 6: independent review of the PR** (as PR 1), fixes test-first; push, PR, CI, message the mascot session, merge; staging rolled-back smoke: create lines for a fictitious employee, run the week cron, justify, validate, sheet quantities.

---

## PR 3 — recovery, 02c (`feature/hr-overtime-recovery`)

### Task 3.1: recovery type, credits, absence from the request date

**Files:**
- Create: `his_hr_time/models/hr_leave_allocation.py`, `his_hr_time/data/hr_leave_type_recovery.xml`, `his_hr_time/wizard/his_hr_recovery_plan.py` + view
- Modify: `his_hr_time/models/his_hr_overtime_week.py` (`_his_after_validate`), `his_hr_time/models/hr_leave.py`, `his_hr_time/__manifest__.py`, security
- Test: `his_hr_time/tests/test_recovery.py` (new)

**Interfaces:**
- Leave type `his_hr_time.leave_type_recovery`: "Recovery Time Off", `requires_allocation` True, `leave_validation_type` `no_validation`, `request_unit` `hour`, `company_id` False, new boolean `his_manager_only` True (field on `hr.leave.type` in his_hr_time): `hr.leave.create` raises `AccessError` for this type unless superuser (all creation goes through the wizard under sudo).
- `hr.leave.allocation` fields: `his_week_id` M2o, `his_origin` Selection `[("overtime", "Overtime"), ("rest_day", "Rest Day Worked")]`, `his_plan_by` Date, `his_reminded` Boolean, `his_derogation` Selection `[("asked", "Asked"), ("postponed", "Postponed"), ("imposed", "Date Imposed"), ("paid", "Paid")]`, `his_paid_hours` Float, `his_paid_date` Date, `his_remaining_hours` computed (allocated − taken validated recovery leaves − paid).
- `_his_after_validate()`: one validated allocation per non-zero `recovery_hours` (origin overtime) and `rest_credit_hours` (origin rest_day), `date_from` = validation day, `his_plan_by` = +`recovery_plan_days`, `date_to` = +`recovery_take_days`. For each recovery request of the week with `recovery_date >= today`: create the leave on that date (hours = min(request hours, remaining), starting at the first scheduled hour of that day, capped at the day's scheduled hours); a past `recovery_date` → activity to the manager "Fix the recovery date".
- Wizard `his.hr.recovery.plan` (allocation, date, hours): the employee's manager or HR admin; creates the validated leave under sudo; refuses dates after `date_to` (→ use "Ask derogation").

- [ ] **Step 1: tests**: `test_credit_created_on_validation` (hours, plan-by, take-by), `test_rest_day_credit_origin`, `test_leave_created_from_request_date`, `test_past_request_date_falls_back_to_manager`, `test_employee_cannot_self_request_recovery`, `test_manager_plans_recovery`, `test_cannot_plan_after_take_by`.
- [ ] **Step 2: run** → FAIL. **Step 3: implement.** **Step 4: run** → PASS. **Step 5: commit.**

### Task 3.2: reminders, derogation, pay items, departure

**Files:**
- Create: `his_hr_time/wizard/his_hr_recovery_derogation.py` + view
- Modify: `his_hr_time/models/hr_leave_allocation.py`, `his_hr_time/data/his_hr_time_cron.xml`, `his_hr_pay/data/his_hr_pay_item_data.xml`, `his_hr_pay/models/hr_employee.py`, `his_hr_pay/models/his_hr_departure.py`, views/menus (HR list+pivot "Recovery balances"), READMEs, fr.po/ar.po of both modules, `docs/HANDOFF.md` (overtime section, rebased on latest main)
- Test: `his_hr_time/tests/test_recovery.py`, `his_hr_pay/tests/test_sheet.py`, `his_hr_pay/tests/test_departure.py` (or the existing departure test file)

**Interfaces:**
- `_cron_his_recovery()` (daily): remaining > 0, no recovery leave, `date_from + recovery_reminder_days <= today`, not `his_reminded` → activity to manager, `his_reminded = True`; remaining > 0 and `date_to < today` and no derogation → `his_derogation = "asked"`, activity to `_his_hr_user("director")`; recovery leaves starting tomorrow → message/activity to the employee's user.
- `action_his_ask_derogation()`: manager or HR admin → `asked` + director activity.
- Derogation wizard (director only, on `asked`): `postpone` (new `date_to` > today → `postponed`), `impose` (date + hours → leave created, `imposed`), `pay` (`his_paid_hours` = remaining, `his_paid_date` = today, `paid`).
- Pay items: `item_recovery_unused_overtime` (code `RECOT`, hours, seq 52, "Unused recovery (overtime)"), `item_recovery_unused_rest` (code `RECRD`, hours, seq 53, "Unused rest-day compensation"). The sheet adds `his_paid_hours` of allocations with `his_paid_date` in the month by origin; recovery leaves are skipped by the leave loop (counted as worked, never "leave without pay item").
- Departure `overtime_hours` = sum of `his_remaining_hours` of the employee's recovery allocations at the departure date.

- [ ] **Step 1: tests**: `test_day7_reminder_once`, `test_day31_goes_to_director`, `test_manager_asks_derogation`, `test_director_postpones`, `test_director_imposes_date`, `test_director_pays_then_sheet_items` (RECOT quantity on that month's sheet), `test_recovery_leave_not_on_sheet`, `test_departure_shows_recovery_balance`, `test_only_director_decides_derogation`.
- [ ] **Step 2: run** → FAIL. **Step 3: implement.** **Step 4: run** `his_hr_time,his_hr_pay` → PASS; full CI replay → green. **Step 5: commit.**
- [ ] **Step 6: independent review of the PR** (as PR 1), fixes test-first.
- [ ] **Step 7: push, PR, CI, message the mascot session, merge; staging rolled-back smoke** of the full chain for a fictitious employee: request → approve → consent → lines → week → validate → credit → plan → derogation pay → sheet item. Update memory notes.
