# HR Wave 1: hire to retire for staff

Date: 2026-11-29. Source: a design conversation with Mohamed, built on the HR
team's own material:

- `~/HR Processes/Wave 1/Processus_RH_TOBE_v1.drawio` (5 pages: overview,
  1 Recruitment, 2 Offer/contract/hiring, 3 Induction and probation,
  4 Departure). Each step carries a `Δn` badge explained in a change log at the
  bottom of its page. This document cites them as "p.2 Δ6".
- `~/HR Processes/Wave 1/HRIS.xlsx`, the HR specification ("cahier des
  charges Odoo RH"). Task numbers cited as "Adm. 36", "Rec. 13", "Onb. 7"
  refer to its Administratif, Recrutement and FormationOnboarding tabs.
  **Ignore the tabs Zoheir, Mehdi, juriste DPO and RH académique.**
- `~/HR Processes/Wave 2/RH_TOBE_01..10_*.drawio`, the next ten processes,
  cited as "W2-05 Δ3".

## 1. Why

HR (8 people, about 140 staff) runs hiring, induction and departures on
paper, Google Forms, Excel and WhatsApp. The HR champions mapped the AS-IS,
then a Lean TO-BE: one end-to-end process where every handover has a trigger
and a named owner, every wait has a deadline and an automatic reminder, data
is entered once and reused, the director only sees exceptions, and every
refusal has a next step.

Odoo already holds the group's identity register (`his.person`, matricule,
RFID badge), access by position (`hr.job` to `his.role`) and the employee
link (`his_hr_base`). Wave 1 hooks real HR work onto that.

This is the first of several HR waves (roadmap "Horizon 2028": leave and
overtime, sickness, payroll elements to PC Paie, then Odoo payroll in
parallel in 2027, GPEC). **Wave 1 must not leave half-built pieces for Wave 2.**
Where a Wave 2 process overlaps Wave 1, it is built now, once (section 4).

## 2. Decisions taken in the conversation

| Decision | By |
|---|---|
| **Recruitment** covers staff only. Teacher recruitment, Campus+ and InSite are out and must not be touched. | Mohamed |
| **Teachers who are employees are in** for the deadline calendar, contract evaluations and renewals, and departure (p.4 Δ1 exists for their fixed-term and semester ends). These start from the employee record, never from Campus+ or InSite data. | Mohamed |
| **Every manager with a team gets an internal Odoo account** (an employee + position, roles by position). Manager steps happen inside Odoo, not by email link. | Mohamed |
| **Odoo Community** stays. No Sign, Documents, Appraisal, Appointment or Payroll from Enterprise. | Mohamed |
| Wave 2 processes may be merged into Wave 1 wherever that avoids building twice. | Mohamed |
| Candidates apply **on the HIS website, which posts to Odoo** (option B). No Odoo Website module. The website **will be rebuilt**: the Odoo side must not depend on the current site. | Mohamed |
| **Build as if the TO-BE were validated.** Workshop decisions arrive later and the code is adjusted then. | Mohamed |
| Architecture: **a shared HR core plus process modules** (option 1, section 5). | Mohamed |
| Delivery order: core + deadlines + departure, then hiring + induction, then recruitment + public endpoint. | Mohamed |

## 3. Goals, non-goals, anti-goals

Goals
- The four Wave 1 processes (TO-BE pages 1 to 4) running in Odoo for staff,
  with the system lane of each BPMN page automated.
- The Wave 2 pieces listed in section 4, built once and used by Wave 1.
- A **personal link** flow (no account, no Website module) for candidates and
  new hires: book an interview slot, accept the offer, upload documents and
  photo, sign acknowledgements. This is the seed of employee self-service.
- A **stable, versioned public endpoint** for the website: open jobs out,
  applications in.
- Hooks where IT, payroll and the future directory (LDAP, SSO) take over:
  tasks today, automatic feeds later.

Non-goals (this wave)
- Leave (W2-01), time and overtime (W2-02), sickness and work accidents
  (W2-03), GPEC (W2-08), monthly QVP (W2-10 except what section 4 pulls in),
  payslips (W2-04 except the CNAS reduction file).
- Payroll calculation. PC Paie stays the payroll engine.
- Directory or account provisioning (UCS/LDAP is a separate project). Wave 1
  creates the IT task and deactivates the Odoo user, nothing more.
- Teacher recruitment, Campus+, InSite (teachers as employees are in for
  deadlines and departure, see section 2).
- A careers website.

Anti-goals (a failure even if it works)
- Breaking anything that works today: the identity register, matricule
  issuance, badges, roles by position, POS cashier loading (`hr.employee`
  fields read by `pos_hr`), Campus+, InSite, maintenance, hygiene.
- A second list of people, jobs, rooms or assets. `his.person` stays the only
  identity, `hr.job` the only job list, `his_patrimoine` the only asset list.
- Sensitive data (medical aptitude, ID documents, exit-interview answers,
  director-only opinions) readable beyond who needs it (Law 18-07).
- An endpoint the public internet can abuse: no origin allowlist, no rate
  limit, unlimited upload size.
- A process that silently waits: every wait in this design has a deadline, a
  reminder and an escalation, or it is a defect.

## 4. Scope: Wave 1 plus what Wave 2 brings in

| Source | Pulled into Wave 1 | Why |
|---|---|---|
| TO-BE pages 1-4 | All of it | The wave itself |
| W2-05 Contract deadlines | All of it: single deadline calendar, online evaluation at J-30, reminder J-15, escalation J-7, HR manager decision, letter from a template, status update, end of contract into Departure | p.3 Δ10 (alert at M+5) and p.4 Δ1 (J-30 before end of fixed-term contract) are this mechanism |
| W2-06 Needs and job description | The job request form, the yearly request window (outside it: replacement or urgent only), interview notes, private opinions of the recruiter and the HR manager (visible to the director), the director's written decision with a 1-month deadline, salary range, one job-description template with versions, CV retention review (Law 18-07) | p.1 starts with "enter the job request" (p.1 Δ1, Δ2, Δ10) |
| W2-04 Payroll | Only the CNAS employer-contribution reduction file: opened at contract signature if eligible, filing deadline J+10, status, reminders, end date into the deadline calendar | Same trigger as p.2 (contract signed) |
| W2-10 QVP | The 1, 3 and 6-month follow-up surveys (recruit and manager), replacing the J+30 point of p.3 Δ9 (W2-10 Δ6); exit-interview reasons stored for turnover (W2-10 Δ4) | Same moments, same data |
| W2-07 Training | The session engine (Event): induction cohorts are sessions of type "Induction"; rooms, invitations, J-1 reminder, attendance, training history on the employee (`hr_skills_event`) | p.3 is a training session; W2-07 reuses it later |
| W2-09 Mobility | Nothing built, but the amendment template and "job change updates position and roles in one go" are written so W2-09 reuses them | Avoid a second amendment mechanism |

Stays in Wave 2: W2-01, W2-02, W2-03, W2-08, the rest of W2-04 and W2-10, and
W2-07 beyond induction.

**Known dependency on Wave 2:** p.4 Δ6 computes the leave balance and
unrecovered overtime at departure (Adm. 39-40). That needs W2-01 and W2-02.
Until they exist, the departure record has two numeric fields HR fills by
hand. When W2-01/02 land, those fields become computed. The roadmap named
leave and overtime as the first pilot; Mohamed chose to start with Wave 1.

## 5. Approaches considered

1. **Shared HR core plus a few process modules (chosen).** One core holds
   what every HR process reuses (employee file, deadline calendar, letter
   templates, personal links and acknowledgements, IT hooks). Process modules
   sit on top. Wave 2 adds modules on the same core without reopening it.
   Follows the repo's pattern (one module per job, identity bridges
   separate). The core goes live without recruitment, so it is useful to the
   current staff at once.
2. **One `his_hr` module.** Fewer files, one version. But recruitment would
   pull Survey and `hr_recruitment` onto every install, every upgrade touches
   everything, tests run as one block, and Wave 2 keeps growing it.
3. **One module per BPMN page (7-8 modules).** Mirrors the drawings, but the
   shared pieces end up duplicated or scattered with much glue. Too heavy for
   an 8-person HR team.

## 6. Design

### 6.1 Module map

```
his_person_core ── his_hr_base (unchanged: hr.employee <-> his.person, matricule, badge)
                        │
                  his_hr_dossier      core: employee file, deadline calendar, letters,
                        │             personal links + acknowledgements, IT hooks, HR roles
                        │
                  his_hr_lifecycle    hiring to signature, induction cohorts, follow-ups,
                        │             contract deadlines (W2-05), CNAS reduction, departure
                        │
                  his_hr_recruitment  job request + decision (W2-06), job description, salary
                                      grid, headcount plan, staff pipeline, interview slots,
                                      evaluations, offer, public endpoint
```

Dependency order equals delivery order: each module depends only on the ones
above it.

- `his_hr_dossier` depends on `his_hr_base`, `hr`, `mail`, `portal`.
- `his_hr_lifecycle` depends on `his_hr_dossier`, `event`, `hr_skills_event`,
  `survey`, `his_patrimoine`, `stock` (induction kits).
- `his_hr_recruitment` depends on `his_hr_lifecycle`, `hr_recruitment`,
  `hr_recruitment_survey`, `calendar`, `his_person_core`.

None of them depends on `campus_teacher_management`, `campus_identity_bridge`
or `insite_recruitment`.

New Odoo modules installed: `survey`, `hr_recruitment_survey`, `event` and
`hr_skills_event` (Event is already installed on staging). Not installed:
`website`, `website_hr_recruitment`, `hr_holidays` (Wave 2).

All UI strings in English source with `i18n/fr.po`, one font, per the repo
rule. Every new module is added to the CI module list.

### 6.2 `his_hr_dossier`: the core

**HR roles and confidentiality.** Groups defined here, granted through
`his.role` entries added to `his_role_catalogue` and given by position like
every other role:

| Role | Who (from the BPMN lanes) |
|---|---|
| Talent Acquisition | Chargé(e) de recrutement / Talent Acquisition & Career Specialist |
| HR Administration | RH administrative (file control, register, contract, departure) |
| HR Training | RH Formation (induction cohorts, kits) |
| HR Payroll | RH Paie (PC Paie, CNAS) |
| HR Manager | Responsable RH (plan check, salary within grid, decisions, escalations) |
| Attendance Officer | Chargé du pointage (schedule) |
| IT Provisioning | Service IT (badge, accounts, equipment, revocation) |
| Executive Director | Existing `role_executive_director`, extended: exceptions only |

The existing `role_hr_officer` stays as it is and counts as "HR" below.
**Team Manager** (added while planning PR 1): the access-policy test of
`his_access_base` forbids opening any `his_` model to every internal user, so
managers reach their reports' records through a "Team Manager" role put on
manager positions, like every other access. Record rules then limit it to
the manager's own team (`employee_id child_of` the manager's employee). Which
employee is whose manager still comes from `parent_id`. Every manager with a
team has an internal account (section 2).

HR Training and Attendance Officer roles arrive with PR 2, where their steps
are built.

Four confidentiality levels from the spec (column Y): **Public, HR, HR
restricted, Sensitive.** Every document type and every sensitive field
carries one. Default mapping (*my call, to be corrected by Mohamed and the
DPO; it is data on the levels, not code*):

| Level | Readable by |
|---|---|
| Public | every internal user |
| HR | every HR role (Talent Acquisition, HR Administration, HR Training, HR Payroll, HR Manager, existing HR Officer) |
| HR restricted | HR Administration, HR Manager |
| Sensitive | HR Manager; HR Administration for medical items only; director-only opinions readable by the Executive Director only |

- A manager sees, for their own reports, the documents and evaluations at
  Public level, the progress of each step, and fit/unfit for work, never
  medical details.
- IT Provisioning and the Attendance Officer see only what their task carries
  (photo, position, start date, assets for IT; schedule and visit dates for
  attendance).
- Exit-interview answers are Sensitive; the main reason (from a list) is HR
  level so turnover reports work.

Any new
field on `hr.employee` that is not on `hr.employee.public` gets
`groups="hr.group_hr_user"` or stricter (lesson from the `pos_hr` blank-till
bug).

**Employee file.**
- Document types: name, confidentiality level, retention period, required
  for which contract types (CDI, CDD, part-time, already defined in
  `his_hr_base`) and at which stage (hiring, contract, departure).
- Documents: one per type per person, attachment, state (missing, uploaded,
  rejected with reason, accepted), who checked it. Held on the employee, and
  on the applicant before the employee exists, moving with the person at
  hiring.
- Completeness is computed from the required list: p.2 Δ4 "automatic
  completeness check" is this computation, not a human step.
- Retention: a scheduled job lists documents and CVs past their retention
  period for a human to archive or delete (W2-06 Δ10, p.4 Δ11). Nothing is
  deleted automatically. Durations are placeholders until legal confirms
  them.

**Deadline calendar** (W2-05 Δ1, Adm. 11). One model listing every dated
obligation per employee: end of probation, end of fixed-term contract,
CNAS reduction filing and end, medical visits, document expiry. Each
deadline knows its source record, its owner, its offsets (alert, reminder,
escalation) and its state. Deadlines are created and updated from their
source (contract dates on `hr.version`, CNAS file, visit), never typed by
hand. One daily scheduled job raises the alerts as activities and emails;
the daily manual check (Adm. 12, W2-05 Δ2) disappears.

**Letter templates.** QWeb reports, each filled from the record it prints:
offer, employment contract, confirmation after probation, amendment
(renewal, and later mobility), end-of-contract notice, reply to a
resignation, work certificate, final-settlement receipt, personnel register
extract, induction welcome card, team announcement card. Wording is
placeholder until HR and legal supply it; the data comes from Odoo, never
retyped (p.2 Δ1, p.4 Δ9, W2-05 Δ7).

**Personal links and acknowledgements.** A record with a secret token,
pointing to what it is about (applicant, employee, departure), a purpose
(book slot, accept offer, upload documents, sign acknowledgement), an expiry
and a state. The link opens a small Odoo page rendered by our controller,
without login and without Website. The page shows only what that purpose
needs.

An **acknowledgement** records who accepted what: typed full name, date and
time, client address, the exact document version shown (hash of the PDF).
Because the legal value of an electronic acknowledgement is still to be
confirmed (overview prerequisites), every acknowledgement also accepts the
**fallback**: HR uploads the signed paper scan. Either one completes the step.

This flow is what later grows into employee self-service (leave requests,
payslips, absence justification in Wave 2). When staff have portal or
internal accounts and SSO, the same pages can require login instead of a
token.

**IT and payroll hooks.** At "contract signed" and at "departure effective",
the core creates the tasks for IT and payroll (activities assigned to the
role holders) with everything they need on the record (photo for the badge,
position, start date, assets). It also does what Odoo can do itself: at
departure it deactivates the Odoo user and removes manual roles; roles that
come from the position disappear with the position. The future directory
sync reads these same events.

### 6.3 `his_hr_lifecycle`

**Hiring to contract signature (p.2).** Entry: an accepted offer from
recruitment, or a direct hire entered by HR (so this module works before
recruitment ships).

1. Offer accepted: the new hire receives a personal link to upload the
   required documents and the photo (p.2 Δ4). Automatic reminder at J+3.
2. File complete: one substantive check by HR Administration (p.2 Δ5).
   Rejection goes back to the new hire with the reason.
3. Contract generated from a **hiring record** (p.2 Δ6) holding the terms:
   contract type, start date, end date, end of probation, wage, schedule
   (entered by the manager at p.1 Δ12). Signed before day one, by
   acknowledgement or scan.

   *Matricule at signature, not before (my call).* Same rule as students
   (`his_person_core`: no lifetime number spent on someone who may never
   join): the hire exists in `his.person` without a number until signature.
   In Odoo 19 `hr.version` requires an employee, and creating an employee
   issues a matricule through `his_hr_base`, so the terms live on the hiring
   record until then.
4. **"Contract signed" is the single trigger** (p.2 Δ6). It fans out, in
   parallel:
   - the employee record and its `hr.version` are created from the hiring
     record, linked to the **existing** `his.person` (never a second one),
     and the matricule is issued by `his_hr_base` as today; documents move
     from the hiring record to the employee;
   - personnel register entry (Adm. 4) and digital filing (Adm. 5, p.2 Δ7);
   - hiring medical visit as a deadline, with one notification to the new
     hire, the manager and the attendance officer (Adm. 6, p.2 Δ9);
   - IT task: badge from the uploaded photo, accounts, equipment (p.2 Δ8);
     the Odoo account and roles come from the position as today;
   - manager task: prepare the welcome, 30-60-90 day plan, buddy (p.2 Δ11);
   - attendance officer task: set the schedule (p.2 Δ10);
   - payroll task: create in PC Paie, CNAS affiliation (p.2 Δ12);
   - CNAS reduction file if eligible, with its J+10 deadline (W2-04 Δ1-3);
   - enrolment in the next induction cohort (p.3 Δ2).
5. Day one: assets handed over (badge, PC, phone, keys) recorded against the
   employee, with an acknowledgement (p.2 Δ13). Serial-tracked assets come
   from `his_patrimoine` (`stock.lot`); items it does not track are free
   lines. This list becomes the return checklist at departure.

The fan-out uses Odoo's onboarding activity plan (`mail.activity.plan`, built
into `hr`) for the human tasks, plus code for what the system does itself.

**Induction cohorts (p.3).**
- Cohort dates are fixed once a year (p.3 Δ1), as Event sessions of type
  "Induction", with the room booked once.
- Each signed recruit is registered automatically to the next cohort (p.3
  Δ2). The participant list is generated; the HR manager is informed and can
  object until J-5 (p.3 Δ5, "to decide in workshop": built as inform-and-
  object; switching to approve-first is a later setting if the workshop
  wants it).
- J-7: one welcome sequence (p.3 Δ3). Announcement to staff with the photo
  (p.3 Δ4) by email or an Odoo channel, replacing WhatsApp. Calendar
  invitations to managers and speakers, who accept or delegate (p.3 Δ6).
- Kits are a stock product consumed per participant, with a minimum stock
  rule that raises a purchase request through the existing purchase flow
  (p.3 Δ7).
- Attendance recorded on the session; the induction lands in the employee's
  training history through `hr_skills_event`.

**Follow-ups.** Surveys at 1, 3 and 6 months to the recruit and to the
manager (W2-10 Δ6), replacing the J+30 questionnaire of p.3 Δ9. Answers
visible to Talent Acquisition and the HR manager.

**Contract deadlines (W2-05).** Applies to every active employee, staff and
teachers alike (section 2). At J-30 before `trial_date_end` or
`contract_date_end`: evaluation survey sent to the manager, with an explicit
recommendation (confirm, renew, do not renew). Talent Acquisition adds the
HR evaluation (Rec. 26). Reminder at J-15, escalation to HR at J-7. The HR
manager records the decision (who decides, HR or direction, is still open:
built as HR manager). The matching letter is generated (confirmation,
amendment, end notice) and acknowledged. The contract status and the
deadline calendar update; "do not renew" opens a departure. The evaluation
is kept on the employee's internal CV (resume lines).

**Departure (p.4).** One departure record per departure, whatever the
reason: resignation, end of fixed-term contract, failed probation, other
(p.4 Δ2). Teachers included; for them the handover step covers courses and
grade entry (p.4 Δ4), and the departure only reads the employee record, never
Campus+ or InSite data. Dismissal has its own legal procedure and is only recorded here
(reason "other").

1. Registered by HR Administration with reason, notice, effective date. For
   a resignation, the **receipt date** is mandatory: it is the legal starting
   point (Adm. 36).
2. Parties notified and the checklist generated from what was recorded at
   hiring: assets to return, accesses to revoke (p.4 Δ3).
3. Formal reply or notice generated and acknowledged (Adm. 37).
4. Up to the effective date, in parallel: asset return checked by the
   manager, who validates the clearance (quitus, Adm. 38) with automatic
   reminders and HR alert while items are missing (p.4 Δ12); handover
   organised by the manager (p.4 Δ4); exit interview as a survey, one main
   reason from a list (p.4 Δ7, Rec. 42); leave balance and unrecovered
   overtime entered by hand until Wave 2 (p.4 Δ6).
5. At the effective date: IT revocation task, Odoo user deactivated (p.4 Δ5,
   Adm. 43); payroll task with the final-settlement elements (p.4 Δ8).
6. Work certificate and final-settlement receipt generated (Adm. 41) and
   handed over against acknowledgement (Adm. 42); CNAS exit declaration as a
   deadline (p.4 Δ10).
7. File archived with its retention period (p.4 Δ11); the employee is
   archived; the record is closed.

Odoo's own departure fields on `hr.version` (`departure_reason_id`,
`departure_date`, `departure_description`) are filled from this record, so
native reports keep working. Departure reasons extend `hr.departure.reason`.

### 6.4 `his_hr_recruitment`

**Job request and decision (W2-06, p.1 Δ1-2).**
- One form filled by the requesting manager: the need, the job description
  (one template, versioned, W2-06 Δ7-8), logistics needs (W2-06 Δ7, Rec. 9),
  the reason (in plan, outside plan, replacement, urgent).
- Yearly request window opened and closed by dates; outside it only
  replacement or urgent requests are accepted (W2-06 Δ1).
- Talent Acquisition records the interview with the requester on the form
  (W2-06 Δ2). Talent Acquisition and the HR manager give their opinions in
  parallel, in fields only the director can read (W2-06 Δ3).
- The HR manager checks the request against the **headcount plan** (p.1 Δ2).
  In plan: approved and launched. Outside plan: the director decides, in
  writing, among all solutions (recruit, training, mobility,
  reorganisation, refuse), with a 1-month deadline and reminder (W2-06 Δ4).
  A refusal notifies the requester with the reason.
- The decision fixes the salary range and budget (W2-06 Δ6) and creates or
  updates the `hr.job`, which feeds the yearly needs table as a report
  (W2-06 Δ5, p.1 Δ13).

**Headcount plan and salary grid.** Two small tables keyed on `hr.job`:
planned headcount per year, and salary min/max per job. Both are
prerequisites HR has not delivered yet: the tables ship empty and the rules
treat "no plan line" as outside plan and "no grid" as an exception, so
nothing is approved by default.

**Staff pipeline (p.1).**
- Staff applications are `hr.applicant` on non-Campus jobs, with their own
  stages. Talent Acquisition checks the talent pool before publishing (p.1
  Δ3, Rec. 11) and internal candidates first (W2-06 Δ9: seniority of at least
  one year checked automatically).
- Publishing a job makes it appear in the public endpoint's job list.
- Applications arrive with screening answers (p.1 Δ4), so the systematic
  phone call disappears.
- The requesting manager keeps or rejects each CV with a reason within 2
  days; reminder at J+2, escalation to the HR manager at J+4 (p.1 Δ5,
  Rec. 13). Rejected candidates are notified automatically (p.1 Δ6).
- Interview slots: the manager publishes availability; the candidate books
  through a personal link and fills the application form online;
  confirmation and J-1 reminder to everyone (p.1 Δ7, Rec. 14-15). Slots are
  our own small model on `calendar.event`, following the Campus+ slot
  pattern without depending on it. No-show: a new slot.
- Interview evaluation: one shared survey grid, filled in parallel by the
  recruiter and the manager (p.1 Δ8, Rec. 16), with daily reminders after
  24 h.
- Both approve, or the candidate is refused with notification and a request
  for talent-pool consent (Law 18-07); the flow loops to the next shortlisted
  candidate or republishes (p.1 Δ9).
- Salary proposed against the grid (p.1 Δ10). Within the grid: the HR
  manager validates candidate and salary (p.1 Δ11). Outside: the director
  validates the exception. In parallel the manager enters schedule and
  working days (p.1 Δ12, Rec. 18).
- At **"candidate + salary validated"** the candidate is matched or created
  in `his.person` with `his.person._find_or_flag_match` (the group's single
  matching algorithm, human confirmation when uncertain), never through
  `campus_identity_bridge`.

**Offer (p.2 Δ1-3).** Generated from the template with the validated data,
sent as a personal link; the candidate accepts or refuses online; reminder
at J+3. Refusal closes the application and returns to the next candidate or
the pool. Acceptance hands over to `his_hr_lifecycle` hiring step 1, and the
requester and HR Training are told the arrival date (Rec. 21, Onb. 2).

**Public endpoint, for any website.** Versioned under one prefix (for
example `/his/hr/api/v1/`), documented in the module README with request and
response examples, independent of the current website because it will be
rebuilt:
- `GET jobs`: published staff jobs (title, department, description, location,
  contract type, closing date, screening questions).
- `POST applications`: identity, contact, CV file, answers, talent-pool
  consent (required to be explicit, Law 18-07), source.

Hardening copied from Campus+ `application_api.py` (pattern, not dependency):
allowed origins as a setting, rate limit per address and per email, real
client address behind the proxy, maximum payload and file size, strict
validation, generic error messages. Applications create `hr.applicant` only;
they never create `his.person` or partners linked to an existing person
(the `_inverse_partner_email` lesson from the identity bridge).

### 6.5 Delays and placeholders

Every delay in this design (J+2/J+4, J+3, J-30/J-15/J-7, J-5, J-7 welcome,
J+10 CNAS, 1/3/6 months, 1-month director deadline) is a setting with the
TO-BE value as default. Legal durations (CNAS filing and exit declaration,
retention periods, probation length per contract type) are settings marked
"to confirm by legal". Letter wording, survey questions, the cohort calendar,
the headcount plan and the salary grid are data HR fills; the code ships
sensible placeholders and never hard-codes them.

## 7. Delivery

Three PRs, each merged before the next starts, never stacked:

1. **`his_hr_dossier` + the deadline, CNAS and departure parts of
   `his_hr_lifecycle`.** Works on the current employees: file, deadline
   calendar fed from their contracts, contract-deadline evaluations,
   departures. Accepted on staging with sample contracts.

   *Data gap (my call):* the production seed workbook
   (`HR_Data_Collection CLEAN 2026-10-26.xlsx`, 392 employees) has start
   date and manager but **no contract type, contract end date or end of
   probation**. Without them the calendar starts empty in production. Ask HR
   to add those three columns to the seed workbook; the seed importer then
   fills `hr.version`. No separate importer in this wave.
2. **Hiring to signature and induction** (rest of `his_hr_lifecycle`):
   direct hires by HR, documents by personal link, contract, the fan-out,
   cohorts, follow-ups.
3. **`his_hr_recruitment`**: job requests, plan and grid, pipeline, slots,
   evaluations, offer, public endpoint.

Each PR: tests for every rule above that has a branch, full CI replay locally
(ruff, pylint-odoo, i18n export, tours where there is UI), installed and
clicked through on staging per role before it is called done.

## 8. Risks

- **Teachers in deadlines and departure.** Teacher employees are created by
  Campus+/InSite flows. A test must prove the deadline calendar and departure
  never write to Campus+ or InSite records.
- **Campus+ fields on every applicant.** `campus_teacher_management` adds
  fields to all `hr.applicant` (`campus_hiring_state` defaults to
  `not_selected`) and `campus_identity_bridge` acts on them in `create` and
  `write`. A test must prove a staff applicant never triggers Campus+ logic
  or the Campus+ identity bridge, with and without Campus+ installed.
- **Upstream regressions.** New fields on `hr.employee`, `res.users` or
  `hr.version` can break modules that read them (POS cashier loading,
  maintenance, hygiene). Run the upstream suites, not only the new modules.
- **Draft TO-BE.** The workshop may move steps. Settings over constants
  (6.5) keep most changes out of the code.
- **Sensitive data.** Medical, ID and exit-interview data under Law 18-07:
  access tests per role, like the existing access-policy tests in
  `his_access_base`.
- **Website rebuild.** Mitigated by the versioned endpoint.

## 9. Left to the builder

- Model and field names, state machines, and how the deadline calendar
  stores its source (reference field or per-source links).
- Whether the departure record wraps Odoo's departure wizard or replaces it
  in the UI, as long as the native departure fields end up filled.
- How assets are recorded against an employee (a holder on `stock.lot` in
  `his_patrimoine`, or a handover record), as long as `his_patrimoine` stays
  the only asset list.
- Job-description versioning mechanism.
- Token format, expiry defaults and the look of personal-link pages (same
  brand as the rest: navy `#003874`, teal `#00acc0`).
- Which steps are activity-plan templates and which are code.
