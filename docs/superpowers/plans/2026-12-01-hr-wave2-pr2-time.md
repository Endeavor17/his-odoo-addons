# HR Wave 2, PR 2: turnstiles, attendance anomalies, overtime (`his_hr_time`)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new module, `his_hr_time`. ZKTeco turnstile punches come into Odoo by file or through the external API, become `hr.attendance` per work day, and every morning yesterday is matched against the working schedule, approved leave, public holidays, shift changes and approved overtime. Mismatches become anomalies that the employee justifies online and the Attendance Officer accepts or refuses; unanswered ones turn unjustified. Overtime is computed by an Algerian Odoo 19 overtime ruleset and approved automatically when a manager approved it in advance (or recorded an emergency). Monthly counters raise threshold alerts.

**Architecture:** Raw punches (`his.hr.punch`) are the source; `hr.attendance` is rebuilt from them per employee and work day (first punch in, last punch out), so a re-import or a late punch heals the day. The work day of a punch is its local time shifted by the schedule's `his_day_start_hour` (night shifts stay one day). Matching produces `his.hr.time.anomaly` records; shift changes (`his.hr.shift.change`) override the schedule for given dates; overtime requests (`his.hr.overtime.request`) drive the native overtime-line status.

**Tech Stack:** Odoo 19 Community, `hr_attendance` (+ `hr_holidays_attendance`, auto-installed with `hr_holidays`), Python.

**Spec:** `docs/superpowers/specs/2026-12-01-hr-wave2-time-to-pay-design.md` §6.4 (all), §6.2 (roles), §3 anti-goals (false-anomaly flood), §8 step 2. PR 1 interfaces used as they are: `hr.leave` (`his_certificate`, `_his_param`), `hr.employee._his_non_accruing_days`, group `his_hr_leave.group_hr_employee`, `res.company._his_hr_user(role)`, `res.users._his_lang_env()`.

## Rulings (decided without asking; reviewed at the end)

1. **Work day of a punch** = local date of (punch − `resource.calendar.his_day_start_hour` hours), default 0. A night-guard schedule set to 12 keeps 20:00 → 06:00 on one work day. Replaces the spec's "shift window with margins": one number per schedule, nothing to tune per shift.
2. **Attendance rebuild**: per (employee, work day) with ≥ 2 punches, one `hr.attendance` (check_in = first, check_out = last), tagged `his_from_punches`; existing tagged attendances of that day are replaced. One punch only → no attendance, a `missing_punch` anomaly. Attendances not tagged (typed by HR) are never touched.
3. **Matching** runs for one work day: anomalies of that day still `open` are deleted and recomputed (idempotent; justified/decided ones are kept). Kinds: `absence` (expected, no attendance), `late` (first punch > expected start + `late_tolerance_minutes`), `early` (last punch < expected end − tolerance), `missing_punch`. Expected start/end = first/last calendar attendance interval of that weekday (shift change calendar if any), minus validated leave and public holidays; a pending certificate leave (PR 1 `his_certificate`, state confirm/validate1) also covers. Partial leave: only the uncovered part is checked (absence only when nothing is covered and no attendance).
4. **Flood guard**: if no punch at all was imported for that work day in the company, no anomaly is created and the Attendance Officer gets one activity "No turnstile data for %s". 
5. **Notifications off by default** (`his_hr.anomaly_notify` False): anomalies exist and the officer works them, employees and managers are not notified until HR switches it on (rollout: one month in parallel). The response deadline still runs only when notifications are on; when off, nothing turns unjustified automatically.
6. **Justification reasons** are a small configurable list (`his.hr.absence.reason`: name, `paid`); seeded: Medical appointment (paid), Family emergency (unpaid), Transport strike (paid), Forgot badge (paid), Other (unpaid). PR 3 links them to pay items.
7. **Overtime pre-approval** auto-approves an overtime line when the requests of that employee and day (state approved) total ≥ the day's overtime duration; otherwise the line stays `to_approve` for the officer. Company `attendance_overtime_validation` set to `by_manager` at install. A manager's request is approved at once (setting `his_hr.overtime_hr_threshold_hours` 0 = never needs HR); above the threshold per month it waits for HR Manager.
8. **Emergency** = an overtime request of kind `emergency` dated in the past, allowed up to the anomaly response deadline (setting, days), flagged for HR in lists.
9. **HIS ruleset** "Algeria (to validate)": quantity rule week 40 h +50 % paid; timing rule non-working days ×2 paid; tolerance 15 min employer/employee. Set as the ruleset of every current version at install (post_init) and as default for new versions.
10. **Turnstile feeder access**: catalogue-free service role "Turnstile Feed" (`his.role`, kind service) in this module's data, granting group `group_hr_time_feed` with create/read on punches only. The feeder calls `his.hr.punch.his_import_rows(rows)`.
11. **Unjustified absences stop annual-leave accrual**: `_his_non_accruing_days` adds days of `absence` anomalies in state `unjustified` or `refused`.
12. **Counters** per employee and month are computed on demand (`_his_month_counters`); a monthly cron (1st) creates `his.hr.time.alert` rows for employees over a threshold (settings empty = off) and an activity for the manager and HR Administration.

## Global Constraints

- Branch `feature/hr-wave2-pr2` in worktree `.worktrees/hr-wave2-pr2`, cut from `origin/main` after PR #95. PR against `main`.
- `his_hr_time` 19.0.1.0.0, depends on `his_hr_leave`, `hr_attendance`. Added to CI `MODULES`.
- English source, `i18n/fr.po`, French unaccented-ASCII comments, no ACL on `base.group_user` for `his_` models, new `hr.employee`/`hr.version` fields grouped.
- Parameters (`noupdate`, settings block "Attendance", each "to validate"): `his_hr.late_tolerance_minutes` 10, `his_hr.anomaly_response_days` 2, `his_hr.anomaly_notify` False, `his_hr.threshold_unjustified_days` 0 (off), `his_hr.threshold_late_count` 0 (off), `his_hr.overtime_hr_threshold_hours` 0 (off), `his_hr.punch_columns` "personnel_id,timestamp,device,direction".
- Commits by Endeavor, no trailer. Test command: `~/odoo-test-scripts/hr-wave2-pr1/` scripts adapted (base adds `hr_attendance`), `check.sh "his_hr_dossier,his_hr_lifecycle,his_hr_leave,his_hr_time" "/his_hr_time"`.

## Review Focus

1. **A day with no import at all** → zero anomalies, one officer activity. → Task 4 `test_no_import_day_raises_no_anomaly`.
2. **A night shift 20:00 → 06:00** on a schedule with day start 12 → one attendance, no missing punch. → Task 2 `test_night_shift_is_one_work_day`.
3. **Re-importing the same file twice** → no duplicate punch, attendance unchanged. → Task 2 `test_reimport_is_idempotent`.
4. **A public holiday / validated leave / pending sick declaration** → no anomaly. → Task 4.
5. **A swap between two employees** → each is matched against the other's schedule that day; open anomalies recomputed. → Task 5 `test_swap_recomputes_both`.

---

### Task 1: Module, roles, punches and the feeder
Files: `his_hr_time/{__init__,__manifest__,hooks}.py`, `security/*`, `models/{his_hr_punch,hr_employee,hr_version,resource_calendar}.py`, `data/his_hr_time_params.xml`, `data/his_hr_time_role.xml`, `tests/{common,test_punches}.py`, CI list.
Produces: `hr.employee.his_zk_personnel_id` (Char, groups hr.group_hr_user, unique per company), `hr.version.his_time_tracked` (Boolean default True, groups hr.group_hr_user), `resource.calendar.his_day_start_hour` (Float 0..23), `his.hr.punch` (`personnel_id`, `employee_id` matched, `timestamp` UTC, `device`, `direction` in/out/False, `work_date`; unique (personnel_id, timestamp, device)), `his.hr.punch.his_import_rows(rows: list[dict]) -> dict(created, duplicates, unmatched)`, group `group_hr_time_feed`, service role.
Tests: `test_import_matches_employee_and_dedups`, `test_unmatched_personnel_id_kept`, `test_feeder_can_only_create_punches`, `test_work_date_uses_day_start_hour`.

### Task 2: Attendance rebuild and the file import wizard
Files: `models/his_hr_punch.py` (`_his_rebuild_attendances(pairs)`), `models/hr_attendance.py` (`his_from_punches`), `wizards/his_hr_punch_import.py` (+ view; CSV and XLSX via Odoo's `base_import` readers), menu "Attendance" under HR Files for the officer.
Tests: `test_first_and_last_punch_make_the_attendance`, `test_night_shift_is_one_work_day`, `test_reimport_is_idempotent`, `test_hr_typed_attendance_untouched`, `test_file_import_csv`.

### Task 3: Overtime ruleset, pre-approval, emergency
Files: `data/hr_attendance_overtime_data.xml`, `hooks.py` (ruleset on versions, company validation by_manager), `models/his_hr_overtime_request.py`, `models/hr_attendance_overtime_line.py` (`_compute_status`), views + menu (managers: "Overtime Requests").
Tests: `test_preapproved_overtime_auto_approved`, `test_overtime_beyond_request_waits`, `test_emergency_after_the_fact_within_deadline`, `test_emergency_too_late_refused`, `test_manager_requests_only_for_own_team`.

### Task 4: Daily matching and anomalies
Files: `models/his_hr_time_anomaly.py`, `models/his_hr_absence_reason.py`, `data/his_hr_absence_reason_data.xml`, `data/his_hr_time_cron.xml` (daily matching 06:00, hourly deadline), views (employee "My Anomalies", officer list), security (own / team read / officer all).
Produces: `his.hr.time.anomaly._his_match_day(work_date, employees=None)`, `.action_justify(reason_id, note, attachment)` (employee), `.action_accept()` / `.action_refuse(reason)` (officer), `_cron_his_deadline()`.
Tests: `test_absence_late_early_missing`, `test_no_import_day_raises_no_anomaly`, `test_public_holiday_and_leave_cover`, `test_pending_sick_declaration_covers`, `test_rematch_keeps_justified`, `test_notifications_off_by_default`, `test_deadline_turns_unjustified_when_notify_on`, `test_employee_sees_only_own_anomalies`, `test_unjustified_absence_stops_accrual`.

### Task 5: Shift changes and swaps
Files: `models/his_hr_shift_change.py` (+ views, manager menu), matching reads it.
Tests: `test_shift_change_uses_other_calendar`, `test_swap_recomputes_both`, `test_shift_change_after_deadline_refused`.

### Task 6: Monthly counters and threshold alerts
Files: `models/his_hr_time_alert.py`, monthly cron, `hr.employee._his_month_counters(year, month)`.
Tests: `test_counters`, `test_thresholds_off_when_empty`, `test_alert_once_per_month_with_history`.

### Task 7: Settings, README, translations, CI replay, final review, PR
