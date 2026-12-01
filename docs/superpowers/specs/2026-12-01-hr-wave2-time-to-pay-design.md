# HR Wave 2, part 1: time to pay (leave, sickness, attendance, payroll items)

Date: 2026-12-01. Source: a design conversation with Mohamed, built on the HR
team's TO-BE drawings and specification:

- `~/HR Processes/Wave 2/RH_TOBE_01_Conges.drawio` (W2-01 leave),
  `RH_TOBE_02_Pointage_HeuresSup.drawio` (W2-02 attendance and overtime),
  `RH_TOBE_03_Maladie_AT_Maternite.drawio` (W2-03 sickness, work accidents,
  maternity), `RH_TOBE_04_Paie_Abattements_Bulletins.drawio` (W2-04 payroll).
  Steps carry `Δn` badges explained in each page's change log; this document
  cites them as "W2-02 Δ6".
- `~/HR Processes/Wave 1/HRIS.xlsx`, tab Administratif, tasks 1 and 7-35
  (cited as "Adm. 33").
- The Wave 1 design, `docs/superpowers/specs/2026-11-29-hr-wave1-design.md`,
  whose modules this builds on (`his_hr_base`, `his_hr_dossier`,
  `his_hr_lifecycle`, `his_hr_recruitment`, all on main and on staging).

## 1. Why

HR is slow to validate its own drawings. Mohamed's rule: **build as if the
TO-BE processes were validated**, and adjust the code when the workshop
decisions arrive. Waiting is not an option.

Today leave is on paper, sick notes are carried to the HR office, turnstile
data is consolidated by hand from several Excel files, weekend work is tracked
on paper and paid as overtime without prior approval, and the monthly
attendance is retyped into PC Paie. About 140 payslips are printed, stamped
and handed out each month.

These four processes are one chain: leave and sickness are absences the
attendance check must recognise, and all three feed the monthly payroll
items. The roadmap ("Mission HR, Horizon 2028") names leave and time as the
first pilot, and Odoo as the single source of variable pay items. This part
also closes the one known Wave 1 gap: the departure record's leave balance
and unrecovered overtime, typed by hand until now (Wave 1 spec section 4,
p.4 Δ6).

## 2. Decisions taken in the conversation

| Decision | By |
|---|---|
| Wave 2 is split. **Part 1 (this document): W2-01, W2-03, W2-02 and the rest of W2-04.** Part 2 (training W2-07, mobility W2-09, QVP W2-10) gets its own design later. **GPEC (W2-08) is out of Wave 2** (roadmap 2028, the drawing itself says "model now, build later"). | Mohamed (agreed to the proposed split) |
| **Treat the TO-BE as validated.** Where the drawings leave a value open (thresholds, deadlines, rates), it becomes a setting with a default, labelled "to validate" in the UI, never a hard-coded constant. | Mohamed |
| Payroll period = calendar month (PC Paie closes on the last day). Schedules are fixed but shifts get swapped and emergencies happen. Hourly-paid teachers are out of scope for now. | Mohamed |
| **Approach A**: Odoo's own `hr_holidays` and `hr_attendance` plus **one HIS monthly sheet** that is the single source of payroll items. Not built on `hr_work_entry` (section 5). | Mohamed |
| **Every employee gets an internal Odoo account** (Community: no per-user fee). Employees use Odoo's own Time Off screens; staff without a computer go through HR or their manager, who enter on their behalf. | Mohamed |
| Turnstile import into `hr.attendance` is the **single pay source** for time; the maintenance/hygiene `maintenance.university.workday` stays operational and is never paid. All workers go through the ZKTeco turnstiles; overtime is on paper today. | Mohamed (2026-11-29) |
| Odoo Community only; PC Paie stays the payroll engine. | Mohamed (Wave 1) |

## 3. Goals, non-goals, anti-goals

Goals
- The four TO-BE pages running in Odoo, with each page's system lane
  automated.
- Employees request leave, declare sickness with a photo of the certificate,
  justify attendance anomalies and read their payslips themselves.
- One monthly sheet per company and month, computed from approved leave,
  validated overtime and attendance anomalies, checked by exception, locked,
  and exported to PC Paie.
- The departure record's leave balance and overtime computed, no longer typed.

Non-goals (this part)
- Payroll calculation (PC Paie stays). The electronic company stamp on
  payslips (W2-04 Δ5, legal validity unconfirmed): payslips are published as
  PC Paie produces them.
- The program that reads the ZKTeco devices on campus. Odoo exposes the
  import; the campus-side feeder is a separate piece (section 6.4).
- Training, mobility, QVP, GPEC (part 2 / later).
- Disciplinary procedure beyond the alert and history (Adm. 34: HR "may
  engage" it; the questionnaire model is HR's to supply).
- A second presence model: `maintenance.university.workday` is not touched.

Anti-goals (a failure even if it works)
- Breaking what works: identity register, matricule, badges, roles by
  position, **POS cashier loading** (`pos_hr` reads `hr.employee`; any new
  employee field not on `hr.employee.public` needs `groups=`), Campus+,
  InSite, maintenance, hygiene, Wave 1 HR flows.
- An employee reading another employee's leave reasons, certificates,
  anomalies, payslips or balances. A manager reading medical details (they
  see "sick leave" and the dates, never the certificate or diagnosis). Law
  18-07.
- **A flood of false anomalies.** One missing import must not mark 140 people
  absent; a public holiday or approved leave must never produce an anomaly.
- A payroll export built from data that can still change: what was exported
  for a month is exactly what the locked sheet says, and changing the past
  after the lock is visible and deliberate.
- A wait without a deadline: every approval and justification below has a
  deadline, a reminder and an escalation.

## 4. Scope by TO-BE step

| Step | Where |
|---|---|
| W2-01 Δ1-8 leave request, automatic checks, manager approval with reminder/escalation, HR only for special leave, certificate PDF, legal register, balance update | `his_hr_leave` |
| W2-03 Δ1-9 online declaration with certificate photo, conformity checklist, 48 h work-accident countdown and pre-filled declaration, procedures by type, certificate visible to payroll, J-5 return visit, fitness on the employee, manager prepares the return | `his_hr_leave` |
| Adm. 35 / W2-02 Δ2 medical visits (CNAS, occupational health) codified so they are not unjustified absences | `his_hr_leave` (a leave type) |
| W2-02 Δ1-10 nightly turnstile import, matching, J+1 anomaly report, online justification, accept/refuse, unjustified after deadline, overtime approved in advance, counters and thresholds | `his_hr_time` |
| W2-02 Δ8-9 monthly sheet checked by exception, locked, exported to PC Paie; W2-04 Δ4 import into PC Paie | `his_hr_pay` |
| W2-04 Δ5 payslips published to the employee | `his_hr_pay` |
| W2-04 Δ1-3 CNAS reduction file | Already in Wave 1 (`his_hr_lifecycle`) |
| p.4 Δ6 leave balance and unrecovered overtime at departure | `his_hr_pay` (computes the Wave 1 fields) |
| Employee accounts for all staff + self-service role | `his_hr_leave` (first module that needs it) |

## 5. Approaches considered

1. **Native modules plus a HIS monthly sheet (chosen).** Leave and sickness are
   `hr.leave` with HIS leave types; turnstile punches become `hr.attendance`
   and overtime uses Odoo 19's native overtime rulesets and approval. One new
   model holds the monthly sheet, one line per employee per payroll item,
   computed from approved leave, validated overtime and anomalies, then
   locked and exported. That sheet is what PC Paie reads now and what a
   payroll engine would read in 2027.
2. **Monthly sheet on `hr_work_entry`.** The shape Odoo payroll expects. But
   in Community, work entries come only from the working schedule; generating
   them from attendance is Enterprise. We would rebuild that and a conflict
   layer for an engine nobody has chosen. Rejected; if the 2027 engine wants
   work entries, the locked sheet can produce them then.
3. **Build on `maintenance.university.workday`** (Abdo's presence model, used
   by hygiene). Rejected: it would be a second time record competing with
   the turnstile import Mohamed chose as the only pay source.

Employee access was decided separately: internal accounts for all (chosen)
versus portal accounts (native leave and attendance screens do not run in the
portal: every screen rebuilt) versus personal emailed links (a permanent key
to someone's HR data, fails for staff without email).

## 6. Design

### 6.1 Module map

```
his_hr_dossier / his_hr_lifecycle   (Wave 1, unchanged except where noted)
        │
  his_hr_leave    hr_holidays: HIS leave types, approval deadlines, certificate,
        │         register, sickness/work accident/maternity, medical visits,
        │         fitness, employee accounts + self-service role
        │
  his_hr_time     hr_attendance: turnstile import, daily matching, anomalies,
        │         justification, overtime pre-approval, counters, thresholds
        │
  his_hr_pay      monthly sheet, lock, PC Paie export, payslip publication,
                  departure balances
```

- `his_hr_leave` depends on `his_hr_lifecycle` (deadlines, documents,
  departure, medical-visit deadline) and `hr_holidays`.
- `his_hr_time` depends on `his_hr_leave` and `hr_attendance`
  (`hr_holidays_attendance` comes with them for overtime-as-leave).
- `his_hr_pay` depends on `his_hr_time`.
- New Odoo modules installed: `hr_holidays`, `hr_attendance` (if not already),
  `hr_holidays_attendance`.
- English source strings, `i18n/fr.po`, one font, every new module added to
  the CI module list, roles added to `his_role_catalogue` in a separate data
  file (catalogue role data is `forcecreate="0"`).
- Three PRs, in this order, **each based on main and merged before the next
  is opened** (no stacked PRs).

### 6.2 Roles and access

Existing roles reused: Team Manager, HR Administration, HR Payroll, HR
Manager, Attendance Officer, Executive Director (HR).

| Role | Wave 2 rights |
|---|---|
| **Employee (new)** | Own leave requests, balances, declarations, anomalies and justifications, own payslips and leave certificates. Nothing about anyone else. |
| Team Manager | Approves annual leave of their team, sees team leave and anomalies (type and dates; never certificates), requests overtime in advance, prepares returns. |
| HR Administration | Time Off officer: approves special leave, checks sickness certificates, work-accident declaration, return visits, legal register, enters leave on behalf of staff without access. |
| Attendance Officer | Imports punches, accepts/refuses justifications, approves overtime not covered by a pre-approval, checks and locks the monthly sheet. |
| HR Payroll | Reads certificates (Adm. 26), exports the locked sheet, uploads payslips. |
| HR Manager | Everything above; the only one who reopens a locked month. |

**The Employee role is granted to every employee account**, not by position:
it is the self-service base every person has. How it reaches the user is the
builder's call within `his_access_base`'s model (for example a role implied by
the "employee" account type), as long as the access review still reports
drift correctly.

**Accounts for every employee.**
- At hiring, "contract signed" (Wave 1) also creates the user if the employee
  has none, with the login and invitation below.
- For existing staff, a server action on the employee list creates the
  missing users in one batch, with a report of who was skipped and why.
- Login = work email when there is one, otherwise the matricule. Employees
  with an email get Odoo's invitation; the others get an initial-password
  sheet printed by HR (a QWeb report, one per employee, handed over in
  person). *(My call: matricule as fallback login because it is unique and
  already on the badge.)*
- The account is deactivated at departure (already done by Wave 1).

**Confidentiality.**
- Sickness, work-accident and maternity certificates are Sensitive with the
  medical flag (Wave 1 levels): readable by the employee, HR Administration
  and HR Payroll (Adm. 26), never by the manager. HR Payroll's access is
  widened to these absence-certificate types only, not to hiring medical
  results (Wave 1 keeps those from payroll). Native `hr.leave`
  attachments are readable by whoever reads the leave, so certificates on
  these types must be stored or ruled so the manager cannot open them. Tested
  with a manager user.
- Fitness result (fit, fit with restrictions, unfit) visible to the manager;
  restrictions text and visit details Sensitive.
- Payslips and leave certificates are documents of the employee's file
  (`his.hr.document`) with a new "visible to the employee" flag on the
  document type; a record rule lets employees read their own documents of
  those types only.

### 6.3 `his_hr_leave`: leave, sickness, medical visits (W2-01, W2-03)

**Leave types** (data, editable; Algerian defaults to be validated by legal):

| Type | Balance | Approval | Notes |
|---|---|---|---|
| Annual leave | Allocation with an accrual plan: 2.5 days per month worked, capped at 30 per reference year (Loi 90-11 art. 41) | Team manager only (W2-01 Δ5) | Reference period start is a setting (default 1 July) |
| Unpaid leave | None | Manager then HR Administration | Special leave (W2-01 Δ5) |
| Exceptional paid leave (marriage, birth, death, ...) | None, maximum days per reason | Manager then HR Administration | One type or one per reason: builder's call |
| Maternity | None, default 98 days | HR Administration | Certificate required |
| Sick leave | None | HR Administration (conformity, Adm. 23) | Certificate required, Sensitive |
| Work accident | None | HR Administration | Certificate required, 48 h countdown |
| Medical visit (CNAS, occupational health) | None, by hours | Entered by HR Administration, validated | Adm. 35: never an unjustified absence |
| Overtime recovery | Overtime balance (`hr_holidays_attendance`) | Team manager | Only where the overtime rule says "recover" rather than "pay" |

Each type carries a **pay item** (section 6.5) so the monthly sheet knows how
to count it (paid leave, unpaid, sick, work accident, maternity...).

**Unit and accrual** *(my calls, from the law, "to validate")*:
- All day-based types count **calendar days** (Loi 90-11 art. 41 says 30
  calendar days; maternity and CNAS sick days are calendar days too). Odoo
  counts only scheduled working days by default, so these types are computed
  on a 7-day basis; a two-week leave costs 14 days. The per-type unit is a
  setting.
- Annual leave follows the legal reference year: days earned from 1 July to
  30 June become usable on the following 1 July (setting: usable as earned).
  Employees see both "available" and "accruing". The opening-balance import
  takes both numbers.
- Months worked: periods the law treats as work (paid leave, sickness, work
  accident, maternity, justified absences) accrue; unpaid leave and
  unjustified absence do not. Unused leave does not carry over past the end
  of the following period by default (setting).

**Request and checks (W2-01 Δ1-2).** Native: the employee requests in Time
Off (web or mobile); Odoo blocks overlaps, insufficient balance and invalid
dates. HR Administration can request on behalf of anyone (the paper path
stays).

**Approval deadline (W2-01 Δ3, Adm. 1).** A daily job finds requests waiting
for the manager longer than the approval deadline (setting, default 48 h):
reminder to the approver; after a second delay (setting, default 48 h more)
an escalation activity to HR Administration, who can approve or refuse in the
manager's place. A refusal requires a reason (native) and notifies the
employee.

**On validation (W2-01 Δ4, Δ6).**
- Balance updated (native).
- Leave certificate ("titre de congé") generated as PDF, stored as a document
  of type "Leave certificate" on the employee file (visible to the employee),
  and emailed to the employee.
- The absence is visible to attendance matching and to the monthly sheet by
  reading `hr.leave`; nothing is copied.

**Legal register (W2-01 Δ7, Adm. 19).** A printable report for a chosen
period: each validated leave with employee, matricule, type, dates, days and
an empty signature column, printed in batch for signing. Its legal form
(paper or digital) is still to be confirmed by legal; the report is the same
either way.

**Opening balances.** A one-off import of each employee's current annual
leave balance as an allocation, from a sheet HR fills (template provided).

**Sickness, work accident, maternity (W2-03).**
1. The employee (or HR on their behalf) declares the absence as a leave of
   the matching type with a photo or scan of the certificate (W2-03 Δ1). The
   leave exists at once: the manager is notified (type and dates only) and
   attendance matching sees it (Δ2).
   *(My call)* A declaration still waiting for HR's check already
   suppresses anomalies on its days, so a sick employee is never chased
   while HR checks; it is a blocking item for the monthly lock. If HR
   refuses it, the days become ordinary open anomalies with a fresh response
   deadline: nobody loses pay over a paperwork fault without a chance to fix
   it.
2. **Transmission delay**: if the declaration arrives later than the setting
   (default 48 h after the leave start) it is flagged late for HR.
3. **Conformity check (Δ3, Adm. 23)**: declaring launches an activity plan
   for HR Administration with the checklist for that type (identity, dates,
   medical stamp, delay). Accept = validate the leave. Not conform = refuse
   with the reason; the employee is notified and declares again with the
   corrected document.
4. **Work accident (Δ4, Adm. 24)**: declaring creates a deadline in the
   Wave 1 deadline calendar, new kind "work accident declaration", due 48 h
   after the declaration (setting), owner HR Administration, with escalation
   to HR Manager. A pre-filled declaration PDF is generated from the employee
   file (wording is a placeholder until HR supplies the CNAS form; the data
   comes from Odoo). Marking it filed closes the deadline.
5. **Procedures by type (Δ5, Adm. 25)**: a second activity plan per type,
   empty until HR lists the procedures. The mechanism ships; the content is
   data.
6. **Visible to payroll (Δ6, Adm. 26)**: HR Payroll reads the certificate;
   nothing is copied.
7. **Return (Δ7-9, Adm. 28)**: J-5 before the leave end (setting), a deadline
   "return visit" for HR Administration if the type requires one (setting per
   type, plus a minimum leave length, both "to validate"), and an activity
   for the manager to prepare the return.
8. **Medical visit record (Δ8)**: a small model, one record per visit
   (hiring, periodic, return, other), with date, result (fit / fit with
   restrictions / unfit) and restrictions. Recording a result closes the
   matching deadline, including the Wave 1 hiring medical-visit deadline.
   The latest result shows on the employee.

### 6.4 `his_hr_time`: turnstiles, anomalies, overtime (W2-02)

**Who is tracked.** A "time tracked" flag on the employee's contract version,
default on. Employees without a working schedule that matches their real
presence are switched off and get no anomalies; leave still applies to them.
*(My call, to avoid false anomalies; HR sets the flag.)* **Hourly-paid
teachers are out of scope for now** (Mohamed): not time tracked, not on the
monthly sheet; they get an account and leave like everyone else.

**Punches (W2-02 Δ1, Adm. 9).**
- Each employee carries a ZKTeco personnel ID (HR level field), loaded once
  from the `ZK Personnel ID` column already collected in
  `HR_Data_Collection CLEAN 2026-10-26.xlsx`.
- A raw punch model stores what the turnstiles report: personnel ID,
  timestamp, device, direction if the device gives one. Import is idempotent
  (the same punch imported twice is stored once). Punches whose personnel ID
  matches no employee are kept and listed for the Attendance Officer.
- Two ways in, one code path:
  - **file import** (CSV/XLSX export from the ZKTeco software), with the
    column mapping saved once; used from day one and as the fallback;
  - **a method callable through Odoo's external API by a service account**
    (`his_account_type = "service"`, as n8n already uses), for the nightly
    campus-side feeder. The feeder itself (how it reads the devices: SDK pull
    or the ZKTeco software's database or export) is outside this design and
    still open.
- After each import, attendances are rebuilt for the days touched: per
  employee and day, first punch = check-in, last punch = check-out. A single
  punch on a day is a "missing punch" anomaly. *(My call: first/last because
  breaks are not paid separately; if devices report direction reliably, the
  builder may pair in/out instead.)* Overtime is then computed by Odoo's own
  overtime ruleset.

**Shifts, swaps and emergencies** (Mohamed: schedules are generally fixed,
but employees sometimes switch shifts between them, and someone works in
emergencies).
- Each employee's normal shift is their working schedule (several fixed
  schedules may exist: morning, evening, night). Punches are attributed to the
  expected shift window (start minus a margin to end plus a margin), not to
  the calendar day, so a shift crossing midnight is one shift.
- **Shift change**: the manager records a one-off change for one or more
  dates, either another schedule for one person or a swap between two people
  (both changed in one record). It may be entered before or after the fact,
  up to the anomaly response deadline. Matching uses the changed schedule;
  the anomalies already raised on those dates are recomputed.
- **Emergency work**: work nobody could approve in advance. The manager
  records it after the fact (same deadline), with the reason; it then counts
  as a pre-approval for the overtime of that day and is flagged "emergency"
  for HR.

**Overtime rules.** One Odoo overtime ruleset per company, seeded with
defaults to validate: legal week 40 h; overtime paid at +50 %; work on the
weekly rest day and public holidays at a separate rate; tolerance before
counting (setting). Each rule says pay or recover. Public holidays are
entered each year as company-wide leaves on the calendar (Islamic holidays
move), and a reminder activity asks HR Administration to enter next year's
dates in December.

**Overtime approved in advance (W2-02 Δ6).**
- A manager requests overtime or weekend work for one or more of their
  people: date, planned hours, reason. Their request is the approval
  (setting: require HR Manager approval above N hours per month, default off).
- When attendance produces overtime on that day, Odoo's overtime is
  approved automatically up to the pre-approved hours. Overtime beyond it, or
  without a request, stays "to approve" for the Attendance Officer, who
  approves or refuses with the native screen.
- Odoo's own check-in/out button and kiosk are turned off for employees: the
  turnstile import is the only source of attendance *(my call)*.

**Daily matching (W2-02 Δ2-3, Adm. 29-30).** Every morning, for yesterday
(setting: run time), for each time-tracked employee expected to work
according to their working schedule:
- skip if a validated leave or public holiday covers the time (a partial
  leave covers its hours only);
- otherwise compare with attendance and raise anomalies: **absence** (no
  punch), **late arrival** (first punch after start + tolerance), **early
  departure**, **missing punch**.
- **Safety:** if no punch at all was imported for the day for the whole
  company (import missing), no anomaly is raised; the Attendance Officer gets
  an alert instead. Same per device group if the mapping allows it.
- Employee and manager are notified (activity + email) with the response
  deadline (setting, default 2 working days).

**Anomaly life cycle (Δ4-5, Δ7, Adm. 31-32).**
`open → justified → accepted | refused`, and `open → unjustified` when the
deadline passes without an answer.
- The employee justifies online: a reason from a configurable list (Δ5: the
  reason is the type chosen, no retyping) plus an optional attachment.
- The Attendance Officer accepts or refuses, with a reason when refusing.
- Each reason carries a pay item (paid absence, unpaid absence, ...).
  Unjustified absences and refused justifications count as unjustified.
- HR can also justify on the employee's behalf.

**Counters and thresholds (Δ7, Δ10, Adm. 34).** Per employee and month:
unjustified absences (days), late arrivals (count and minutes). Thresholds
are settings, empty until HR fixes them (no alert while empty). Above a
threshold the manager and HR Administration are alerted; the employee's
history of months over threshold shows repeat cases. The disciplinary step
stays human.

### 6.5 `his_hr_pay`: monthly sheet, PC Paie, payslips (W2-02 Δ8-9, W2-04)

**Pay items.** A small table of payroll items: code, label, unit (days,
hours, minutes), and the PC Paie rubric code (empty until payroll fills it).
Seeded: worked days, paid leave, unpaid leave, exceptional leave, sick leave,
work accident, maternity, justified paid absence, justified unpaid absence,
unjustified absence, late minutes, one line per overtime rate. Leave types
and justification reasons point to an item.

**Monthly sheet (Δ8, Adm. 33).**
- The payroll period is the **calendar month** (Mohamed: PC Paie closes on
  the last day of the month).
- One sheet per company and month, generated after the month ends (cron, plus
  a manual "recompute" while not locked). One line per employee per item,
  with quantity, computed from: validated leave (by type), accepted and
  unjustified anomalies, validated overtime (by rate), worked days from the
  schedule minus absences.
- **Check by exception**: the sheet opens on what needs a look: open
  anomalies still within deadline, overtime still to approve, employees with
  unmatched punches or no schedule. While any blocking item remains the sheet
  cannot be locked (the officer can force with a written reason).
- **Lock**: the Attendance Officer locks. A locked month refuses changes to
  leave, attendance, overtime and anomalies dated in it, except by the HR
  Manager, who must first reopen the month with a reason (tracked in the
  chatter).
- **Corrections** *(my call)*: every export stores a snapshot of what it
  sent. A change to a month already exported is never re-sent as a new
  version of that month; it goes out as catch-up rows ("rappels") on the
  next month's export, each carrying its origin period. That is how a
  payroll that has already paid the month can absorb it.

**PC Paie export (Δ9, W2-04 Δ4).** HR Payroll exports the locked sheet: one
row per employee per item (matricule, period, rubric code, quantity). Format
is a draft CSV until the real PC Paie import format is obtained, then
adjusted; the mapping lives in data (rubric codes), the layout in one export
method. Each export is stored on the sheet with date and user.

**Payslips (W2-04 Δ5, Adm. 10).** HR Payroll uploads the PDFs PC Paie
produces for the month, as one archive of files named with the matricule
*(my call: matching on matricule because PC Paie output naming is unknown;
the builder adapts once a real sample is seen)*. Each file becomes a document
of type "Payslip" on the employee file, visible to the employee, and an email
tells them it is available. Unmatched files are listed, never guessed. Paper
prints on request only.

**Departure balances (p.4 Δ6).** The Wave 1 departure fields
`leave_balance_days` and `overtime_hours` become computed from the annual
leave balance and the unrecovered overtime balance at the effective date,
still editable by HR for a correction (tracked).

### 6.6 Settings (all labelled "to validate")

Manager approval deadline and escalation delay; reference period start;
certificate transmission delay; work-accident declaration delay; return-visit
lead time and per-type rule; anomaly response deadline; lateness tolerance;
monthly thresholds (empty); daily matching run time; overtime rates,
tolerance and pay/recover per rule; HR approval threshold for overtime
requests. Every default comes from the TO-BE or the law cited; none is
invented silently: each is listed in the module README with its source.

## 7. Testing

- Unit tests per module in the repo's style (`TransactionCase`, post_install),
  run with the full CI replay before each PR.
- Access tests with real users per role, including: a manager cannot read a
  sick-leave certificate of their report; an employee sees only their own
  leave, anomalies and payslips; a cashier without HR rights still opens the
  POS (the `pos_hr` lesson); the Wave 1 personal pages still work.
- Anomaly tests: public holiday, full-day and half-day leave, missing import
  day (no flood), single punch, weekend work with and without pre-approval,
  locked month refusing a change.
- One end-to-end smoke on staging per PR, like Wave 1.

## 8. Rollout

1. PR 1 `his_hr_leave`: install, create accounts for existing staff, import
   opening balances, enter this year's public holidays.
2. PR 2 `his_hr_time`: install, load ZK personnel IDs, first imports by file,
   one month in parallel with the current Excel before anyone is notified
   (anomaly notifications behind a setting, default off until HR switches
   them on).
3. PR 3 `his_hr_pay`: install, payroll fills rubric codes, first export
   compared with what was typed into PC Paie that month.

## 9. Open points (do not block the build)

- How the campus-side feeder reads the ZKTeco devices.
- The real PC Paie import format and a sample payslip archive.
- Every "to validate" setting (section 6.6), the procedures per absence type,
  the CNAS work-accident form wording, the legal form of the leave register.

## 10. Left to the builder

Model and field names; whether exceptional leave is one type or one per
reason; how the Employee role is attached to employee accounts within
`his_access_base`; the file-import mapping UI; pairing punches by direction
if devices report it reliably; the exact checklist mechanism (activity plan
or checklist lines), provided HR can edit it without code.
