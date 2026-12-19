# Overtime for all of HIS: turnstile relay + TO-BE 02a/02b/02c

Date: 2026-12-19. Sources: `RH_TOBE_02a_HS_Demande_Autorisation.drawio`,
`RH_TOBE_02b_HS_Execution_Contrepartie.drawio`, `RH_TOBE_02c_HS_Recuperation.drawio`
and `RH_TOBE_02abc_HS_changements_lean.md` (in `~/HR Processes/Abdenour BPMN/TO BE Mohamed/`),
which detail Δ6 of `RH_TOBE_02_Pointage_HeuresSup.drawio`. Builds on the Wave 2 design
`2026-12-01-hr-wave2-time-to-pay-design.md` (§ 6.4 `his_hr_time`, § 6.5 `his_hr_pay`).

## 1. Intent

Overtime costs HIS a lot of money. Maintenance and hygiene produce most of it, but every
department can need it. The goal is one overtime system for the whole university, in which
every hour is:

- **approved before it is worked** (or recorded as an emergency order by the manager),
- **counted once**, from the turnstiles, against what was approved,
- **given back as time off where agreed**, paid otherwise, through the single monthly
  PC Paie export that already exists.

Today overtime is on paper. The HR side of Odoo already holds half of it (section 3) but is
fed by hand: the turnstiles are not connected. This work connects them and builds the
TO-BE.

## 2. Goals, non-goals, anti-goals

Goals
- G0. Turnstile badge events reach Odoo on their own, several times a day.
- G1. 02a: one overtime request (DHS) for every case, emergency included, checked by Odoo
  against the caps, decided once by the HR Manager, confirmed by the employee.
- G2. 02b: weekly matching of punches with approved requests; the manager handles only
  deviations; the HR Manager validates the week in one action; recovered hours go to a
  balance, paid hours to the monthly sheet.
- G3. 02c: recovery taken on a date fixed as early as possible, as a validated absence;
  one Executive Director decision when it cannot be taken in time; unused balance paid
  through the monthly sheet.
- G4. HR and the Executive Director see overtime hours by department, reason and month in
  Odoo (native pivot/graph views).

Non-goals
- One request covering several employees (still one request per person; the manager
  duplicates). *(My call: the whole approval and matching logic is per person.)*
- Cost in money on the dashboard (wages are not reliably in Odoo).
- The legacy balance (« Passif », policy §2.5): out of scope, as the TO-BE says.
- The real PC Paie import format (still open from Wave 2).
- Any change to `maintenance.university.workday` (the maintenance/hygiene clock). It stays
  an operational tool and is never a pay source (decision of 2026-11-29). Once the
  turnstiles feed Odoo, hours worked by maintenance and hygiene without a request surface
  like everyone else's, as deviations (02b).
- Writing anything to ZKBioSecurity.

Anti-goals (a failure even if it works)
- The relay can change door access, or exposes the access-control server to the internet.
- Two ways of counting the same hour for pay (a second export, or the clock as a pay
  source).
- Overtime paid that nobody approved, or approved overtime silently lost.
- Breaking what runs: punch import by file, anomalies, the locked monthly sheet,
  POS cashier loading (`pos_hr` reads `hr.employee`).
- A manager approving their own overtime, or the Attendance Officer approving their own.

## 3. What exists today (do not rebuild)

`his_hr_time`:
- `his.hr.punch.his_import_rows(rows)`: the single entry for punches (file import, or the
  external API with a **service** account holding the "turnstile feed" role
  `his_hr_time.group_hr_time_feed`). Rows: `personnel_id`, `timestamp` (campus local time),
  `device`, `direction` (in/out, optional). Idempotent. Unknown IDs are kept and attached
  once HR enters the ZK personnel ID on the employee (`his_zk_personnel_id`).
- Punches → `hr.attendance` (first/last of the work day) → native Odoo 19 overtime lines
  (`hr.attendance.overtime.line`, status to_approve/approved/refused) from the ruleset
  "Algeria (to validate)": beyond 40 h a week at ×1.5, rest days and public holidays at ×2.
  The native 40 h rule counts Monday-Sunday and dates the excess at week end.
- `his.hr.overtime.request`: employee, date, hours, kind (planned/emergency), free-text
  reason. **The manager's request is the approval** (state approved at creation), except
  above a monthly threshold (HR Manager) or for the Attendance Officer's own overtime
  (Executive Director). Emergency = recorded after the fact within the anomaly deadline.
- `hr.attendance.overtime.line._his_apply_preapproval`: a week's overtime is approved
  automatically when the approved requests of that week cover it (+15 min); otherwise the
  Attendance Officer decides in the native screen.
- A "no turnstile data" alert to the Attendance Officer when nothing was imported for a day
  someone was expected.

`his_hr_pay`: the monthly sheet turns approved overtime lines into pay items by rate
(`item_overtime_150`, `item_overtime_200`), flags lines still to approve, is locked, then
exported to PC Paie in **one** export. Lines of an unpaid rule (rate 0) are not paid
(`test_recovered_overtime_not_paid`). The departure record computes the overtime balance.

`his_hr_leave`: the native "extra hours" and "compensatory days" leave types are archived on
purpose; `hr_holidays_attendance` is not installed. **Recovery does not exist.**

Roles (`his_hr_dossier`): Team Manager (`group_hr_team_manager`, manager = `parent_id`),
Attendance Officer (`group_hr_attendance`), HR Manager = DRH (`group_hr_head`), Executive
Director (`group_hr_director`). `res.company._his_hr_user(role)` picks who receives a role's
tasks.

## 4. Approaches considered

**Turnstile connection.** The access-control server is ZKBioSecurity, on the campus network
only; Odoo is in the cloud and cannot reach it. Its REST API answers but needs an "API
Authorization" client that this installation does not offer (no API client type in Client
Register).
- A. Relay on the ZKBioSecurity server reading its database through a read-only account,
  pushing to Odoo. **Chosen by the user.** Works whatever the licence; outbound traffic
  only; a major ZKBioSecurity upgrade may rename tables (then the relay's query changes).
- B. REST API from a campus relay: cleaner, but not available on this installation.
- C. Open ZKBioSecurity to the internet and let Odoo pull: rejected (exposes the door
  server).
- D. Daily manual file export/import (works today): kept as the fallback, never removed.

**Maintenance/hygiene clock.** Considered as a cross-check against the turnstiles, or as a
temporary pay source. Dropped: once punches flow, unrequested hours of every team already
become deviations; a second count would only duplicate them.

**Where the code goes.** A new `his_hr_overtime` module was considered; rejected because
`his_hr_time` already owns the request and the pre-approval, and `his_hr_pay` the sheet.
*(My call.)* The relay lives in the repo under `tools/zk_relay/` so CI lints and tests it.

## 5. The design

### 5.0 PR 0: the turnstile relay

Runs on the ZKBioSecurity server, as a scheduled task every 15 minutes.

1. Reads from the ZKBioSecurity database, with a database role that has `SELECT` on the
   transaction table(s) it needs and nothing else, the badge events of the last N days
   (setting, default 3): successful passes only (no alarms, no refused badges), on the
   readers listed in its config (the turnstiles), with the person's ID, local time, device
   name and in/out when the reader says it.
2. Sends them in chunks (e.g. 1 000 rows) to Odoo's `his.hr.punch.his_import_rows` over the
   Odoo 19 JSON-2 API (`/json/2/...`, bearer API key of the service account). Re-sending
   the same days is harmless (the import deduplicates), so there is no state file: a missed
   run or a server off for a day catches up on the next run.
3. Writes a log line per run (rows read, sent, created, duplicates, unknown IDs, errors) to a
   rotating log next to it, and exits non-zero on failure. Silent failure is already caught
   in Odoo by the "no turnstile data" alert.

Config file next to the script, readable only by the account that runs the task: database
connection, Odoo URL and database, API key, reader list, look-back days. No secret in the
repo. The relay never writes to the ZKBioSecurity database.

**Unknowns resolved on the server in the first task** (read-only inspection, report, then
the user's OK, per the server change-control rules): operating system; database engine
(ZKBioSecurity bundles PostgreSQL by default, may be SQL Server); the exact table and
columns (expected `acc_transaction`: `pin`, `event_time`, `dev_alias`/`reader_name`,
`event_no`/`event_name`, an in/out state); which event codes are a valid pass; what the
badge person ID (`pin`) looks like and how it relates to HIS staff; whether HR also uses
ZKBioSecurity's own attendance module (its records could be the better source).
Language: Python standard library + the database client shipped with ZKBioSecurity, or a
driver if needed *(builder's call once the server is known)*.

**ZK ID matching.** Before the relay is switched on, HR needs `his_zk_personnel_id` filled
for every tracked employee. One-off help, not product code: export ZKBioSecurity's person
list (ID, name), propose matches with HIS employees by name, HR checks and loads them.

Rollout: staging first (with fictitious-safe settings: notifications off as today), prod
when prod goes live. Old punches imported at first run do not raise anomalies before
`his_hr.matching_start_date`.

### 5.1 PR 1: request and authorisation (02a)

The request (DHS, `his.hr.overtime.request`) gains:
- **Reason** from a closed list (new model, HR-maintained, seeded with the policy §2.3
  reasons once supplied; until then a placeholder list marked "to validate"). The free-text
  field stays as a comment.
- **Planned start** (date + time) instead of a date alone; hours stay.
- **Counterpart**: Pay (increased rate) or Recovery; **recovery date** optional when
  Recovery (02a Δ1, 02c Δ1).
- **Emergency** stays a kind; it may now be entered **before or during** the work, as well
  as after (within the existing deadline). Ticking it is the manager's written order
  (Δ3).

Checks at submission, blocking (Δ2), all settings "to validate":
- planned (non-emergency) start at least 24 h ahead;
- the day's scheduled hours + requested hours ≤ 12 h;
- the week's (Mon-Sun, same week as the native rule) requested overtime ≤ 8 h;
- monthly cap, default 0 = off (the 24 h/month of the champions' version is not in the
  policy, lean.md point 1).
Over a cap, the request cannot be submitted (no exception path in v1; the Executive
Director's derogation applies to recovery only, 02c).

Decision (Δ4, Δ8): **the HR Manager decides every request** in one action: Approve,
Refuse (reason required), or, for an emergency, Regularise. This replaces "the manager's
request is the approval" and the monthly threshold setting, which are removed. The Executive
Director is not in the circuit, except for requests the HR Manager submitted (as a team
manager) and the overtime of the HR Manager or the Attendance Officer: those go to the
Executive Director (no one decides their own).
- Emergency: approved for matching at once (the work may happen now), and queued for the HR
  Manager to regularise by the next working morning. Refusing an emergency does **not**
  remove the hours (they were worked on an order); it records the refusal against the
  manager and alerts them. *(Per lean.md point 2, to confirm by legal.)*
- Reminder and escalation (Δ5): an activity to the HR Manager at submission; if still
  undecided N hours before the planned start (setting, default 4 h), an escalation activity
  to the Executive Director. If the start passes undecided, nothing is approved: any hours
  worked surface as a deviation in 02b.

Employee notification and consent (Δ6): on approval Odoo notifies the employee (date,
times, hours, counterpart). When the counterpart is Recovery, the employee agrees or
declines in Odoo; an employee without an Odoo account gives a paper agreement that the
manager records with a tick *(my call: most hygiene workers have no account yet)*. **No
agreement recorded by the time the week is validated (02b) = the counterpart becomes Pay.**

Recurring reason (Δ7): on the 1st of each month, a reason used by the same department in
each of the last 3 months (setting) raises an alert (existing `his.hr.time.alert`) to the
Executive Director, to revise staffing.

### 5.2 PR 2: execution and counterpart (02b)

*Section 10 (points 1-3, 8, 9) refines this section and wins where they differ.*

- **Weekly matching** (Δ1) keeps the existing pre-approval logic, but covered lines are
  marked **matched** instead of approved: approval moves to the weekly validation.
- **Deviation** (Δ2): overtime not covered by an approved request (no request, more than
  approved, missing punch) creates a deviation for the employee's manager, who
  **justifies** (with a reason) or **rejects** it within 48 h (setting). Reminder at expiry,
  then the deviation goes to the HR Manager unanswered (Δ3).
- **Weekly validation** (Δ4): a week record per company (Mon-Sun) lists matched lines and
  decided deviations; the HR Manager validates it in one action: matched and justified
  lines become approved, rejected ones refused. Rejected hours are not overtime; their
  treatment beyond that (plain pay, warning to the manager) is open (lean.md point 3), so
  v1 refuses them and keeps them visible. A setting "HR validates every week" (default yes,
  per the policy) can be turned off to fall back on today's automatic approval of covered
  weeks (lean.md point 6).
- **Counterpart** (Δ5-Δ7), applied at validation:
  - Pay: as today, approved lines reach the monthly sheet by rate (one export).
  - Recovery (agreed): the hours credit the employee's **Recovery** balance (02c) and are
    not paid. *(The line keeps its rate; the sheet skips lines whose request is a
    recovery. Builder may choose the mechanism.)*
  - Rest day or public holiday worked (art. 36): paid at its rate **and** an equal recovery
    credited, regardless of the counterpart chosen *(per 02b Δ5, to validate)*.
- The departure record's overtime balance reads the Recovery balance.

### 5.3 PR 3: recovery (02c)

*Section 10 (points 4-6) refines this section.*

- A **Recovery** leave type (HIS, in hours, half days allowed), no employee self-request:
  only the manager or HR create recovery leaves for an employee.
- Each validated recovery credit is an allocation with two dates: **plan by** (15 days) and
  **take by** (30 days), settings.
- Date in the request (Δ1): once the credit exists, Odoo creates the validated absence on
  that date for the hours actually credited.
- Otherwise the manager fixes the date with the employee in one entry, which creates the
  validated absence (Δ2, Δ4). Reminder to the manager at day 7 without a date (Δ3);
  reminder to the employee the day before.
- If the manager declares a date before day 30 impossible, or at day 31 with hours left,
  the case goes to the **Executive Director**, who records one written decision (Δ5):
  dated postponement (new take-by date), imposed date (creates the absence), or exceptional
  payment: the remaining hours go to the monthly sheet as a dedicated pay item (Δ6), in the
  same single export.
- HR is out of the flow (Δ7): a native list/pivot of recovery balances, dates and
  decisions.

### 5.4 Reporting (G4)

Pivot and graph views on overtime lines and requests: hours by department, reason, month,
counterpart, status. HR Manager and Executive Director. No new screen.

## 6. Roles summary

| Who | Does |
|---|---|
| Team Manager | Submits requests (never for self), handles deviations, records paper consent, fixes recovery dates |
| Employee | Agrees or declines recovery, sees own requests and balance |
| HR Manager (DRH) | Decides every request, validates the week |
| Executive Director | Escalations, own-team/Attendance Officer requests, recurring-reason alerts, recovery derogations |
| Attendance Officer | Punch import and ZK IDs as today; no longer decides overtime |
| Turnstile feed (service) | Creates punches only |

## 7. Settings "to validate" (all in the Attendance block)

24 h notice; 12 h a day; 8 h overtime a week; monthly cap off; HR Manager decision lead
4 h; deviation answer 48 h; HR weekly validation on; recurring reason 3 months; recovery
plan-by 15 days, take-by 30 days, manager reminder day 7; relay look-back 3 days and
frequency 15 min (relay config).

## 8. Open points (do not block the build)

1. Policy §2.3 reason list (needed to seed reasons; placeholder until then).
2. Legal: refused emergency still paid; fate of rejected deviations; art. 36 double
   counterpart; 24 h/month cap.
3. HR Manager decision lead time (proposed 4 h).
4. Direction removed from approvals (02a Δ8) and HR from recovery (02c Δ7): to confirm.
5. Weekly validation of every week vs deviations only.
6. Access to the ZKBioSecurity server (admin on the machine) for PR 0.

## 9. Left to the builder

Model and field names; how "matched" is stored on overtime lines (the native status is
computed and recreated on every attendance write, see Wave 2 traps); whether the week is a
model or a grouped view with a button; the recovery allocation mechanism (native
`hr.leave.allocation` with an HIS type is expected); the relay's language and driver once
the server is known; migration of existing staging requests (test data, may be reset).

## 10. Decisions after the builder check (my calls, the user was away; all overrulable)

1. **Partial coverage.** The unit stays the week (Mon-Sun) and the overtime lines of that
   week. Allowed hours = approved request hours of the week + justified deviation hours.
   Worked overtime up to the allowed hours is approved; only the excess is a deviation.
   At validation, lines are filled in date order: a line fully inside the allowed hours is
   approved; the line that crosses it is approved with `manual_duration` set to the covered
   part (the native field the sheet and the departure already pay from); lines beyond are
   refused. A rejected deviation therefore never removes the approved hours. Because the
   native code recreates lines on every attendance write, the validated week keeps its
   allowed and recovered hours and re-applies them to recreated lines (as the pre-approval
   does today).
2. **Recovery vs pay.** Per week: recovery hours = min(hours of approved Recovery requests
   with consent, approved ×1.5 hours of the week); the rest is paid. Deviations are always
   Pay (nobody consented). Recovery is taken from the ×1.5 lines in date order and stored
   on each line (`his_recovered_hours`); the sheet pays `manual_duration - recovered`.
   Rest-day / public-holiday lines (×2) are always paid **and** credit an equal recovery
   (art. 36), whatever the counterpart.
3. **Missing punch / approved but not worked.** A missing punch is not an overtime
   deviation: it stays in the existing anomaly flow (the Attendance Officer fixes the
   attendance; the line then appears and is matched). Deviations come only from overtime
   lines. Approved but not worked is not a deviation: nothing is paid or credited, and the
   week shows approved vs worked.
4. **Recovery date fixed in the request.** Must be after the Sunday of the overtime week.
   The absence is created when the week is validated (the credit exists). If the date is
   already past by then, the credit falls back to manager planning (02c Δ2) with an
   activity.
5. **Paying unused recovery.** Each credit carries its origin: overtime (×1.5 never paid)
   or rest-day compensation (already paid ×2). Two pay items: "Unused recovery (overtime)"
   and "Unused rest-day compensation"; PC Paie applies the amounts. At departure the
   recovery balance replaces today's "approved hours not yet exported" figure and is shown
   only (as today), not sent to a sheet automatically.
6. **Recovery taken on the sheet.** Invisible to pay: counted as worked time, not flagged
   as a leave type without pay item.
7. **Staging feed.** No real badge data goes to staging without the user's OK (staging
   holds real staff names next to fictitious accounts). PR 0's acceptance is the relay's
   own tests plus a dry-run mode that prints what it would send; its one target is set in
   its config (prod when prod goes live). The relay cannot be installed until someone has
   admin access to the ZKBioSecurity server.
8. **Own lines.** In the weekly validation, lines of the HR Manager and the Attendance
   Officer are decided by the Executive Director, as for requests.
9. **Weekly validation setting off** = a nightly job validates every week that has no open
   deviation, so both modes run through the same code.
