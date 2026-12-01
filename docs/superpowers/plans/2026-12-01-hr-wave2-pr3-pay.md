# HR Wave 2, PR 3: monthly pay sheet, PC Paie export, payslips, departure balances (`his_hr_pay`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new module, `his_hr_pay`. Once a month ends, a sheet per company and month lists, per employee, the pay items computed from validated leave, decided attendance anomalies and approved overtime. The Attendance Officer checks it by exception and locks it. HR Payroll then exports it to PC Paie, with later corrections carried on the next export as catch-up rows, and uploads the payslips PC Paie produces into each employee's file. The Wave 1 departure record's leave balance and unrecovered overtime become computed.

**Architecture:**
- **Data:** pay items (`his.hr.pay.item`) are data, holding the PC Paie rubric codes; leave types and justification reasons point to them.
- **Sheet:** `his.hr.pay.sheet` holds `his.hr.pay.line` rows (employee, item, quantity), rebuilt by `action_compute` while in draft.
- **Lock:** a locked month refuses human changes to the records it reads.
- **Export:** each export (`his.hr.pay.export`) stores the rows it sent. What has been sent for a month is the sum of every export row with that origin period, so any difference with the sheet's current lines goes out as catch-up rows on the next export.

**Tech Stack:** Odoo 19 Community, `hr_holidays`, `hr_attendance`, Python `csv` / `zipfile`.

**Spec:** `docs/superpowers/specs/2026-12-01-hr-wave2-time-to-pay-design.md` §6.5 (all), §4 rows "W2-02 Δ8-9", "W2-04 Δ5", "p.4 Δ6", §6.2 roles, §3 anti-goals ("A payroll export built from data that can still change"). Interfaces it relies on:
- **PR 1:** `hr.leave.type.his_calendar_days`, `hr.leave._his_public_holidays`, `hr.employee._his_entitlement`, `_his_reference_period`, `his.hr.document.type.employee_visible` / `payroll_visible`, `res.company._his_hr_user(role)`, `res.users._his_lang_env()`.
- **PR 2:** `his.hr.time.anomaly` (`kind`, `state`, `minutes`, `reason_id`, `work_date`), `his.hr.absence.reason`, `his.hr.punch` (`employee_id`, `work_date`), `hr.attendance.overtime.line` (`status`, `manual_duration`, `amount_rate`, `date`), `_his_match_day`.

## Rulings (decided without asking; reviewed at the end)

1. **Who is on the sheet:** employees of the company whose contract overlaps the month and whose version has `his_on_pay_sheet` (new Boolean, default True, groups `hr.group_hr_user`). HR switches it off for hourly-paid teachers (spec: not on the sheet).
2. **Day counting:**
   - A leave of a `his_calendar_days` type counts the calendar days inside the month, public holidays excluded unless the type includes them.
   - Other day-unit types count the working days of the employee's schedule inside the month (`_get_work_days_data_batch(..., compute_leaves=False)`).
   - Hour-unit leave (medical visit) counts `number_of_hours` for leave starting in the month.
3. **Anomalies:**
   - An accepted absence goes to its reason's item.
   - An unjustified or refused absence goes to "Unjustified absence".
   - Days = `minutes / (hours_per_day × 60)`, rounded to the half day.
   - Unjustified or refused late/early minutes are summed into "Late minutes". Accepted ones count nothing.
4. **Overtime:** approved lines of the month are grouped by `amount_rate` to the item whose `overtime_rate` equals it, with hours = `manual_duration`. A rate with no item is a blocking issue.
5. **Worked days** = the schedule's working days in the month (public holidays removed, contract period only) minus day-unit leave days and absence days.
6. **Blocking issues**, shown in the sheet's "To check" tab; any one of them prevents the lock unless a force reason is written:
   - open anomalies of the month;
   - overtime lines of the month still `to_approve`;
   - leave of the month still `confirm`/`validate1`;
   - punches of the month without an employee;
   - employees on the sheet without a schedule;
   - an overtime rate with no item.
7. **Lock:**
   - The Attendance Officer (or HR Manager) locks. A force reason is posted in the chatter.
   - Locked months refuse **human** (non-sudo) create/write/unlink on `hr.leave` (any overlap), `hr.attendance` (`check_in` date), `hr.attendance.overtime.line` (`date`) and `his.hr.time.anomaly` (`work_date`), and the anomaly actions (justify/accept/refuse).
   - System processes (sudo: punch import, rebuild, rematch) still run. Their effect is a correction, carried by the next export (ruling 9).
   - The daily rematch skips locked days.
8. **Reopen:** HR Manager only, with a reason posted in the chatter. The state goes back to draft, which allows a recompute.
9. **Export:**
   - **Who and when:** HR Payroll only, on a locked sheet; every line's item needs a rubric code.
   - **Rows:** this month's lines, plus a catch-up row for each (employee, item, origin month) where an earlier exported month's current lines differ from the sum of all export rows sent for that month.
   - **CSV layout** (`;`, UTF-8): `matricule;period;rubric;quantity;origin_period`, period `YYYY-MM`.
   - **Stored:** the rows and the file, on `his.hr.pay.export` (date, user).
   - A month is exported once. Re-exporting is refused, since corrections go out with the next month.
10. **Payslips:**
    - **Upload:** HR Payroll uploads a ZIP of PDFs for an exported sheet. A file belongs to the employee whose matricule appears in its file name, whole-token match (`[^0-9A-Za-z-]` separators).
    - **Filing:** each matched file becomes a `his.hr.document` of the new type "Payslip" (`stage` contract, `confidentiality` hr, `multiple`, `employee_visible`, `payroll_visible`), named "Payslip YYYY-MM". The employee is told by a chatter message on their document, with a notification to their user's partner.
    - **Edge cases:** unmatched or ambiguous files are listed, never guessed. A second upload for the same employee and month replaces the document's file.
11. **Departure balances:** `leave_balance_days` and `overtime_hours` on `his.hr.departure` become computed (stored, `readonly=False`, tracked), recomputed when `effective_date` or `employee_id` changes.
    - **Leave:** remaining annual allocation, i.e. validated allocations valid at the effective date minus validated annual leave taken up to it, plus `_his_entitlement(reference start, effective date)` earned in the current reference year, rounded to the half day.
    - **Overtime:** approved overtime hours (`manual_duration`) dated after the last exported month and up to the effective date. These are not yet paid.
12. **Cron:** daily. On the 1st, it creates and computes the previous month's sheet for each company if missing, with an activity to the Attendance Officer.

## Global Constraints

- Branch `feature/hr-wave2-pr3`, worktree `.worktrees/hr-wave2-pr3`, cut from `origin/main` (`773d142`). PR against `main`.
- `his_hr_pay` 19.0.1.0.0, depends on `his_hr_time`. Added to CI `MODULES`.
- English source, `i18n/fr.po`, French unaccented-ASCII comments, no ACL on `base.group_user` for `his_` models, new `hr.employee`/`hr.version` fields grouped, every default "to validate" in the README.
- Commits by Endeavor, no trailer. Tests: `TransactionCase` on PR 2's `HisTimeCase` (frozen at 2027-03-09). Months under test are February 2027 (closed) and March 2027 (current).
- Test command: the PR 2 scripts adapted (`t.sh "his_hr_pay" "/his_hr_pay"`); full CI replay before the PR.

## Review Focus

1. **A leave spanning two months** counts only its days inside each month. → Task 2 `test_leave_across_months_split`.
2. **A correction after export** (HR Manager reopens February, an absence turns accepted, recompute, relock) goes out with the March export as a catch-up row with origin `2027-02`, and February cannot be exported again. → Task 4 `test_correction_goes_out_as_catch_up`.
3. **The officer approving an overtime line or justifying an anomaly in a locked month** is refused, while a punch import for that month still works. → Task 3 `test_locked_month_refuses_human_changes`.
4. **A payslip file whose name matches no matricule, or two**, is listed and not filed. → Task 5 `test_unmatched_and_ambiguous_payslips_listed`.
5. **An employee reading another employee's payslip** is refused. A manager cannot read their team's payslips. → Task 5 `test_payslip_visible_to_owner_only`.

---

### Task 1: Module, pay items, item links
**Files:** `his_hr_pay/{__init__,__manifest__}.py`, `security/{his_hr_pay_security.xml,ir.model.access.csv}`, `models/{his_hr_pay_item,hr_leave_type,his_hr_absence_reason,hr_version,hr_employee}.py`, `data/his_hr_pay_item_data.xml` (noupdate), `views/his_hr_pay_item_views.xml`, `tests/{__init__,common,test_items}.py`, CI list.

**Interfaces:**
- **Produces:**
  - `his.hr.pay.item`: `code` (Char, unique), `name` (translate), `unit` (days/hours/minutes), `rubric_code` (Char), `overtime_rate` (Float), `sequence`, `active`.
  - Seeded xmlids: `item_worked_days`, `item_annual`, `item_unpaid`, `item_exceptional`, `item_sick`, `item_work_accident`, `item_maternity`, `item_medical_visit` (hours), `item_absence_paid`, `item_absence_unpaid`, `item_absence_unjustified`, `item_late_minutes` (minutes), `item_overtime_150` (hours, rate 1.5), `item_overtime_200` (hours, rate 2.0).
  - Item links: `hr.leave.type.his_pay_item_id` and `his.hr.absence.reason.his_pay_item_id`, set by data on PR 1's types and PR 2's reasons (paid reasons → `item_absence_paid`, unpaid → `item_absence_unpaid`).
  - `hr.version.his_on_pay_sheet` (+ related on `hr.employee`).
  - Groups: HR Payroll edits items; Attendance Officer and HR Administration read them.
- Tests: `test_seeded_links` (annual type → `item_annual`, reason_family → `item_absence_unpaid`), `test_item_code_unique`, `test_only_payroll_edits_rubric` (officer write → AccessError).

### Task 2: Monthly sheet and its computation
**Files:** `models/{his_hr_pay_sheet,his_hr_pay_line}.py`, `views/his_hr_pay_sheet_views.xml`, `data/his_hr_pay_cron.xml`, menu HR Files > Payroll.

**Interfaces:**
- **Produces:**
  - `his.hr.pay.sheet`: `company_id`, `month` (Date, first day), `state` (draft/locked/exported), `line_ids`, `issue_ids` (`his.hr.pay.issue`: `sheet_id`, `kind`, `employee_id`, `description`), `force_reason`, `export_ids`, mail thread. Unique (company, month).
  - `action_compute()` (draft only): rebuilds the lines and issues.
  - `_cron_his_monthly(today=None)`.
  - `his.hr.pay.line`: `sheet_id`, `employee_id`, `item_id`, `quantity`.
  - `hr.employee._his_pay_quantities(first, last) -> dict[item, float]` per rulings 2-5.
- **Tests:**
  - `test_quantities_by_item`: in February 2027, a validated 3-day annual leave, an accepted absence (reason transport), an unjustified absence, 25 unjustified late minutes and 4 h approved at 1.5. Assert `item_annual` 3, `item_absence_paid` 1, `item_absence_unjustified` 1, `item_late_minutes` 25, `item_overtime_150` 4, and `item_worked_days` = 20 − 3 − 2 = 15.
  - `test_leave_across_months_split`.
  - `test_off_sheet_employee_absent`.
  - `test_cron_creates_previous_month_once`.
  - `test_recompute_only_in_draft`.

### Task 3: Check by exception, lock, reopen, locked-month guard
**Files:** `models/his_hr_pay_sheet.py` (`action_lock(force_reason=False)`, `action_reopen(reason)`, wizard `his.hr.pay.reason` for force/reopen), `models/his_hr_pay_lock.py` (`_his_check_pay_lock(company, dates)` on the sheet model + overrides on `hr.leave`, `hr.attendance`, `hr.attendance.overtime.line`, `his.hr.time.anomaly`), anomaly matching skips locked days (override `_his_match_day`).

**Tests:**
- `test_issues_listed` (one per kind of ruling 6).
- `test_lock_blocked_by_issues_unless_forced`: the reason is in the chatter.
- `test_locked_month_refuses_human_changes`: the officer approving an overtime line, the employee justifying, and the manager approving a leave all raise UserError; a sudo punch import works.
- `test_only_hr_manager_reopens`.
- `test_rematch_skips_locked_days`.

### Task 4: PC Paie export with catch-up rows
**Files:** `models/{his_hr_pay_export,his_hr_pay_export_row}.py`, export button + exports tab on the sheet.

**Interfaces:**
- **Produces:**
  - `his.hr.pay.sheet.action_export() -> his.hr.pay.export`.
  - `his.hr.pay.export`: `sheet_id`, `date`, `user_id`, `row_ids`, `file`, `file_name`.
  - `his.hr.pay.export.row`: `export_id`, `employee_id`, `item_id`, `quantity`, `period` (Date), `origin_period` (Date).
- **Tests:**
  - `test_export_csv_rows`: header and one row per line, matricule and rubric.
  - `test_export_requires_lock_rubric_and_payroll`.
  - `test_correction_goes_out_as_catch_up`.
  - `test_month_exported_once`.

### Task 5: Payslips
**Files:** `wizards/his_hr_payslip_upload.py` (+ view), `data/his_hr_pay_document_data.xml` (type "Payslip"), notification.

**Tests:**
- `test_payslips_filed_by_matricule` (PDF named `HIS-2026-000123_2027-02.pdf`).
- `test_unmatched_and_ambiguous_payslips_listed`.
- `test_second_upload_replaces`.
- `test_payslip_visible_to_owner_only`.

### Task 6: Departure balances
**Files:** `models/his_hr_departure.py`.

**Tests:**
- `test_leave_balance_computed`: allocation 10, 3 taken, plus accrued, at the effective date.
- `test_overtime_since_last_export`.
- `test_hr_can_correct_balance` (write keeps the value, tracked).

### Task 7: Settings-free README, translations, CI replay, final review, PR
- README (French, defaults and sources), `i18n/fr.po`, lint, full CI replay.
- One opus reviewer on the branch; fix RED→GREEN.
- PR against main, merge when green, staging `odoo-upgrade his_hr_pay --install`, smoke test.
