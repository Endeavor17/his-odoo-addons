# HR Wave 2, part 2: training, internal mobility, quality of work life

Date: 2026-12-02. Sources:

- The HR team's TO-BE drawings, treated as validated (Mohamed's rule, part 1
  section 2): `~/HR Processes/Wave 2/RH_TOBE_07_Formation_Continue.drawio`
  (W2-07 continuous training), `RH_TOBE_09_Mobilite_Interne.drawio` (W2-09
  internal mobility), `RH_TOBE_10_QVP_Retention.drawio` (W2-10 quality of
  work life and retention). Steps carry `Δn` badges explained in each page's
  change log; this document cites them as "W2-07 Δ5".
- `~/HR Processes/Wave 1/HRIS.xlsx`: tab FormationOnboarding tasks 17-50
  (cited "For. 22"), tab Recrutement tasks 27-44 ("Rec. 39"), tab
  Administratif tasks 21-22 ("Adm. 21").
- The Wave 1 design (`2026-11-29-hr-wave1-design.md`) and the part 1 design
  (`2026-12-01-hr-wave2-time-to-pay-design.md`), whose modules are on main
  and on staging: `his_hr_base`, `his_hr_dossier`, `his_hr_lifecycle`,
  `his_hr_recruitment`, `his_hr_leave`, `his_hr_time`, `his_hr_pay`.

Mohamed asked for this design without a conversation: "decide with best
practices, treat the TO-BE as validated, leave open values as settings
labelled 'to validate'". Every call below is therefore mine unless a source
is cited; section 11 lists them for review.

## 1. Why

Training today is two parallel processes (inter-company with state-approved
schools, intra-company with HTC trainers) with the same twelve steps, each
session validated by the HR manager and the director, documents and the
proforma/order/invoice loop exchanged by email, participants confirmed after
several reminders, paper evaluation sheets and a paper training file
(W2-07 change log). Internal candidates are not spotted when a position opens,
mobility requests are free text, the manager who loses a person is not
consulted, and position changes are applied by hand, often forgetting the old
access rights (W2-09). Quality of work life is not measured, departures are
discovered at the resignation letter, and turnover is computed by hand
(W2-10).

The three drawings are one talent loop: QVP and follow-ups detect a problem,
a retention interview or a refused mobility request produces a development
action, a training action becomes a training need, and turnover measures
whether any of it worked. Part 2 builds that loop on what Wave 1 and part 1
already run.

## 2. What already exists and is reused

| Need | Already built | Where |
|---|---|---|
| Training sessions, rooms, invitations, attendance, training history | Induction cohorts are `event.event` of type "Induction" with a calendar invitation, attendance, and a `hr.resume.line` per attendee (`hr_skills_event`) | `his_hr_lifecycle` |
| 1, 3 and 6-month follow-up questionnaires (W2-10 Δ6, Rec. 40) | `his.hr.followup`, survey links to recruit and manager, read by Talent and HR manager | `his_hr_lifecycle` |
| Exit interview and main exit reason (Rec. 42) | `his.hr.departure.exit_reason_id`, `his.hr.exit.reason` list, exit survey | `his_hr_lifecycle` |
| Signed documents | `his.hr.acknowledgement` (typed-name signature by link or signed paper scan) and the contract amendment report | `his_hr_dossier`, `his_hr_lifecycle` |
| Employee file, documents visible to the employee | `his.hr.document`, `employee_visible` on the document type | `his_hr_dossier`, `his_hr_leave` |
| Positions, job requests decided "training" or "mobility", salary grid | `his.hr.job.request` (decisions `recruit`, `training`, `mobility`, ...), `his.hr.salary.grid`, `hr.job.his_staff` | `his_hr_recruitment` |
| Rights follow the position | Roles by position (`hr.job`), access review | `his_access_base`, `his_role_catalogue` |
| Skills and internal CV | `hr.employee.skill`, `hr.job.skill` (required skills per job), resume lines; Odoo's applicant matching score | `hr_skills`, `hr_recruitment_skills` |
| Supplier file and purchase control | `his.supplier.document`, RFQ sent to Finance with the quote attached, Finance confirmation, director approval thresholds, service-done attestation before payment | `his_purchase`, `his_purchase_finance` |
| Attendance anomalies (retention signal) | Unjustified anomalies per employee and month | `his_hr_time` |
| Roles | Team Manager, HR Training, Talent Acquisition, HR Manager, HR Administration, Executive Director (HR), Employee (self-service, every account); company holders for each | `his_hr_dossier`, `his_hr_leave` |

## 3. Goals, non-goals, anti-goals

Goals
- The three TO-BE pages running in Odoo, each system lane automated.
- One training process for external (approved school) and internal (HTC)
  sessions; the plan approved once; per-session approval only for
  exceptions.
- Internal candidates proposed automatically when a position opens; every
  mobility request decided with both managers' opinions, a signed amendment
  and a position change applied in one go.
- A monthly confidential QVP measure, a monthly manager satisfaction rating,
  a team traffic light, retention cases with recorded solutions, and a
  quarterly turnover report with costs and exit reasons.

Non-goals (this part)
- **GPEC (W2-08)**: competency categories and levels test (Rec. 28),
  performance × potential grid (Rec. 30-32), the GPEC table (Rec. 29), mission
  history (Rec. 27). Out of Wave 2 (Mohamed). Part 2 only uses the skills HR
  records on employees and jobs.
- **Annual evaluation.** No appraisal module (Odoo Community, no Enterprise
  Appraisals). It feeds training needs and mobility requests in the drawings;
  here HR enters those needs and requests directly, and the mobility request
  window can be aligned with the evaluation period.
- Level tests before and after training (Rec. 37, "later").
- A provider portal: providers keep sending documents by email; HR Training
  files them once (section 6.3).
- Learning content (eLearning courses).
- Metabase dashboards for these data (Odoo pivots and PDF reports here;
  Metabase can read the tables later).
- Payroll consequences of a mobility (the new wage reaches PC Paie through
  the contract version, as any wage change does today).

Anti-goals (a failure even if it works)
- **A manager or colleague reading an individual QVP answer**, or anyone
  but Talent Acquisition and the HR manager reading the manager's
  satisfaction rating of a person (Rec. 39). **A team result shown for fewer
  than five respondents** (W2-10 Δ2). Law 18-07.
- **Automatic profiling switched on before HR has informed the staff and
  validated the framework** (roadmap decision "cadrer la conformité Loi
  18-07"; Rec. 43 "cadre ANPDP à valider (profilage)").
- **Bypassing Finance.** Training orders go through the Finance procedure
  unchanged (quote attached, supplier identifiers, Finance confirmation,
  director threshold, service-done attestation).
- A position change that leaves the old access rights in place (W2-09 Δ7),
  or that takes effect before the amendment is signed (Rec. 35).
- A wait without a deadline: every confirmation, opinion and decision below
  has a deadline, a reminder and an escalation (same rule as part 1).
- Breaking what works: induction sessions (they share the Event engine and
  the rooms), follow-ups, departures, purchase flow, **POS cashier loading**
  (every new `hr.employee` field carries `groups=`).

## 4. Scope by TO-BE step

| Step | Where |
|---|---|
| W2-07 Δ1 needs consolidated (manager requests, job requests decided "training", development actions, skill gaps) and prioritised | `his_hr_training` |
| W2-07 Δ2 plan approved once by HR manager + director; exceptions (outside plan or budget) approved within 72 h (For. 22) | `his_hr_training` |
| W2-07 Δ3 approved schools register and HTC trainer pool (For. 19, 37) | `his_hr_training` |
| W2-07 Δ4 provider documents sent once, completeness checked (For. 20, 38, 48) | `his_hr_training` |
| W2-07 Δ5 purchase order from the session, invoice matched to the order (For. 24-26, 31, 43-44) | `his_hr_training` on the existing purchase flow |
| W2-07 Δ6 room booked in the shared HIS/HTC calendar (For. 41) | `his_hr_training` (rooms also used by induction) |
| W2-07 Δ7 managers confirm or replace participants within 48 h, automatic reminder (For. 23, 27, 42) | `his_hr_training` |
| W2-07 Δ8 calendar invitations, acceptance = acknowledgement, J-1 reminder (For. 28, 45, 46) | `his_hr_training` |
| W2-07 Δ9 online hot evaluation at J+1 (For. 30, 47) | `his_hr_training` (survey) |
| W2-07 Δ10 report generated from the evaluations, sent to HR manager and director (For. 33, 49) | `his_hr_training` |
| W2-07 Δ11 digital training file; certificates filed in the employee file and history (For. 32, 50; Adm. 21-22) | `his_hr_training` |
| Development plan per employee (actions from mobility refusals, retention interviews, follow-ups, quarterly plan) | `his_hr_training` (first module that needs it) |
| W2-09 Δ1 request form by type (Rec. 33) | `his_hr_mobility` |
| W2-09 Δ2 Smart Matching on approved positions (Rec. 34) | `his_hr_mobility` |
| W2-09 Δ3 study with automatic seniority check | `his_hr_mobility` |
| W2-09 Δ4 opinions of current and receiving managers | `his_hr_mobility` |
| W2-09 Δ5 reasoned refusal + development action | `his_hr_mobility` |
| W2-09 Δ6 amendment from a template, signed before the effective date (Rec. 35) | `his_hr_mobility` |
| W2-09 Δ7 position, file, internal CV, org chart and access updated at once; vacated position back to the job requests | `his_hr_mobility` |
| W2-10 Δ1 monthly QVP (confidential) and manager satisfaction (Rec. 39) | `his_hr_qvp` |
| W2-10 Δ2 team traffic light, per-person indicators for Talent and HR manager (Rec. 39, 41) | `his_hr_qvp` |
| W2-10 Δ3 alert on cumulated signals, retention interview with solutions (Rec. 43) | `his_hr_qvp` |
| W2-10 Δ4 quarterly turnover rate and cost, exit reasons (Rec. 44) | `his_hr_qvp` |
| W2-10 Δ5 analysis and actions, including targeted managerial training (Rec. 38) | `his_hr_qvp` |
| W2-10 Δ6 1/3/6-month follow-ups | Already built (Wave 1); part 2 adds "follow-up gaps → action" |

## 5. Approaches considered

**Training sessions.**
1. **Event sessions plus a HIS plan layer (chosen).** Induction already runs
   on `event.event` with invitations, attendance and training history; a
   training session is the same object with type "Training". The HIS layer
   adds what Event lacks: needs, the approved plan and budget, exceptions,
   provider documents, the purchase order, managers' confirmation, the
   evaluation report and the file.
2. **eLearning (`website_slides`).** Built for online courses, not for
   classroom sessions bought from a school; no provider or purchase side.
   Rejected.
3. **A standalone training-session model.** Rebuilds registrations,
   attendance, calendar and history that Event already has, and splits
   induction from training. Rejected.

**Evaluations and QVP questionnaires.** Odoo `survey` (chosen), as Wave 1's
follow-ups and exit interview: HR edits the questions without code, scoring
gives a percentage per answer. A custom answer model would be easier to lock
down but every questionnaire change would need a developer. The price of the
survey choice is access: QVP answers must be closed to every survey user
except Talent and the HR manager (section 6.5), and that is tested.

**Manager satisfaction.** A monthly rating grid (one line per direct report,
a score and a concrete example) (chosen) rather than a survey per manager
and person: about 140 survey links a month for twenty managers, where one
screen per manager does the same job.

**Smart Matching.** Odoo's own skill-matching formula (`hr_recruitment_skills`
computes it for applicants against `hr.job.skill`), applied to employees'
skills (chosen). Keyword matching on CV text is unreliable; an external AI
service would send personal data out (Law 18-07). The price: matching is
only as good as the skills HR records on jobs and employees; with none
recorded, no suggestion appears, and the screen says why.

**Modules.** Three modules following the three drawings and the
"one PR, merged before the next" rule (chosen), rather than one large
"talent" module: each can be installed, tested and rolled back on its own.

## 6. Design

### 6.1 Module map

```
his_hr_lifecycle / his_hr_recruitment / his_hr_leave / his_hr_time   (on main)
        │
  his_hr_training   training needs, plan and budget, exceptions, providers
        │           and trainers, rooms, sessions on Event, purchase order,
        │           confirmations, invitations, hot evaluation, report,
        │           training file, development plan
        │
  his_hr_mobility   requests, Smart Matching, opinions, decision, amendment,
        │           position change, vacated position
        │
  his_hr_qvp        monthly QVP and manager satisfaction, team results,
                    retention signals and cases, quarterly turnover report,
                    managerial training proposals, follow-up actions
```

- `his_hr_training` depends on `his_hr_lifecycle` (Event, induction,
  `hr_skills_event`), `his_hr_leave` (Employee role, employee-visible
  documents, approved leave for no-shows), `his_purchase_finance` (purchase
  procedure). New Odoo modules: none (`survey`, `event`, `hr_skills`,
  `calendar`, `purchase` are installed).
- `his_hr_mobility` depends on `his_hr_training` (development plan) and
  `his_hr_recruitment` (job requests, salary grid), plus `hr_recruitment_skills`
  (job required skills and the matching formula; it auto-installs with
  `hr_skills` and `hr_recruitment`, so it is already on staging).
- `his_hr_qvp` depends on `his_hr_mobility` (a retention solution can open a
  mobility request) and `his_hr_time` (anomaly signal).
- Rules from part 1 carry over: English source strings with `i18n/fr.po`,
  French unaccented code comments, French READMEs, every new module in the
  CI module list, new roles (none planned) in a separate catalogue data file,
  every new `hr.employee` field with `groups=`.
- Three PRs in this order, each based on main and merged before the next is
  opened.

### 6.2 Roles and access

No new role. Existing roles gain these rights:

| Role | Part 2 rights |
|---|---|
| Employee | Own training registrations, own certificates (employee-visible type), answers own evaluations and QVP; proposes a training need for themself; submits and follows own mobility requests (without the managers' opinions); reads own development actions. Never another person's data, never their own satisfaction rating or risk signals. |
| Team Manager | Training needs for their team; confirms or replaces their team's participants; gives mobility opinions when asked (sees the request summary, writes only their opinion); rates their direct reports monthly (own lines only, until the month closes). Never QVP answers, never team QVP results (W2-10 sends results to Talent, HR manager and director only), never retention cases. |
| HR Training | Runs training end to end: needs, plan, providers, trainers, rooms, sessions, documents, purchase-order request, attendance, certificates, file, service-done attestation for training orders. Receives managerial training proposals. |
| Talent Acquisition | Runs mobility (study, suggestions, refusals, amendment); reads QVP answers, satisfaction ratings, per-person indicators and retention signals; runs retention interviews; prepares the turnover report and its analysis; owns development plans. |
| HR Manager | Everything above; approves the training plan and exceptions (with the director); validates training reports; follows the quarterly action plan. |
| Executive Director (HR) | Approves the training plan and exceptions; decides mobility requests; receives training reports, QVP team results and turnover reports; decides the quarterly actions. Never individual QVP answers or satisfaction ratings. |
| Finance (existing purchase roles) | Confirms the training order within 48 h, matches the invoice, pays. |

Confidentiality levels follow the HRIS sheet's column Y: training data "HR";
mobility, development plans, turnover "HR restricted"; QVP answers,
satisfaction ratings, per-person indicators and retention cases
"Sensitive" (Rec. 41, 43).

### 6.3 `his_hr_training`: continuous training (W2-07)

**Themes, approved schools, trainer pool (Δ3).**
- Training themes: a short list HR edits (name, optional linked skills).
- Providers are suppliers (`res.partner`) flagged as training providers,
  of two kinds: *approved school* (state-approved, For. 19) or *HTC
  (internal)*. An approved school's state approval is a supplier document
  (`his.supplier.document`, a new type "Training approval" with an expiry
  date): a school whose approval is missing or expired cannot be chosen for
  a session. The Finance supplier identifiers (RC, NIF, NIS, RIB) are the
  existing supplier file: training reuses it, never duplicates it.
- Trainers are contacts of a provider (an HTC trainer is a contact of the
  HTC supplier; an HIS employee who trains is a contact too), flagged as
  trainers, with themes and a CV document. The pool is searchable by theme
  (For. 37: "a place to file trainers' CVs and details").

**Needs (Δ1, For. 17, 34).** A training need names a theme, an employee or a
group (a department and a head count), a priority (urgent first, For. 36),
a source and who raised it. Sources, all landing in one list:
- a team manager for their team, or an employee for themself (the manager
  validates employee proposals: "needs validated by the manager", For. 17);
- a job request decided "training" (`his_hr_recruitment`);
- a development action of type "training" (below);
- skill gaps: at plan preparation, HR Training runs "Refresh skill gaps",
  which lists employees whose recorded skill level is below their job's
  required level (`hr.job.skill`). Run on demand, not continuously, so the
  list does not churn.
A need is *open*, *planned* (attached to a plan line), *done* (its
participant attended), or *cancelled*.

**Plan and budget (Δ1, Δ2, For. 17-18, 35).**
- One plan per company and year, with a budget cap. Plan lines: theme,
  needs covered, planned quarter, internal or external, expected head count,
  estimated cost. Total estimated cost cannot exceed the cap at submission.
- HR Training submits; the HR manager **and** the executive director approve
  (both, as the drawing's lane). Deadline, reminder and escalation as for
  job requests.
- Once approved, sessions created from plan lines are pre-authorised.
  Quarterly review (the drawing's "annual, reviewed each quarter"): at each
  quarter start HR Training gets a task to review the plan; lines added
  after approval are "outside the plan".
- Remaining budget = cap minus the confirmed training orders of the year.

**Sessions.** A session is an `event.event` of the new type "Training",
alongside induction's type. It carries: plan line (if any), theme,
provider kind and provider, trainer, room, dates, cost (from the proforma),
the purchase order, and a HIS status:

```
draft → documents → [exception] → ready → confirmed → done → closed
                         └→ refused                └→ cancelled (any time before done)
```

- *documents*: the provider's documents are being collected.
- *exception* (Δ2, For. 22): the session is outside the plan, or its cost
  exceeds the plan line's estimate beyond a tolerance, or the year's
  remaining budget. The HR manager and the director approve within 72 h
  (reminder, then escalation to the director's holder). Refusal needs a
  reason; the needs go back to *open*.
- *ready*: in plan and budget, or exception approved. Room, order and
  participants run in parallel from here (the drawing's fork).
- *confirmed*: order confirmed by Finance (external and HTC alike),
  room booked, participants confirmed. Invitations go out.
- *done*: attendance recorded. *closed*: file complete.

**Provider documents (Δ4, For. 20, 38, 48).** Each session has a checklist
built from a configurable list per provider kind (defaults: proforma,
technical sheet, trainer CV; for approved schools also a valid state
approval). Documents already on file and still valid (trainer CV, approval)
are ticked automatically: the provider sends them once, not per session.
"Request missing documents" emails the provider the list of what is
missing. HR Training attaches what arrives by email. The session cannot
leave *documents* until the checklist is complete. Finance sees the
session's documents through the order (For. 48: "documents available to
Finance").

**Purchase order (Δ5, For. 24-26, 31, 43-44).** From a *ready* session,
"Request purchase order" creates the request for quotation for the provider
with one service line (a "Training services" product, the proforma amount),
attaches the proforma as the supplier's quote, links it to the session, and
sends it to Finance through the existing "send to Finance" step, with a
Finance task due in 48 h (reminder at the deadline, then the HR manager is
told the order is late, so HR chases Finance rather than the system
escalating inside Finance). Everything after is the existing
Finance procedure: quote rule and director threshold, confirmation, sending
the order to the provider, invoice matching, payment. HR Training's
"close session" records the service-done attestation for training orders
(the purchase procedure lets the requesting department attest; for a
training order that is HR Training). HTC sessions follow the same path (HTC
issues a proforma and an invoice, For. 43). A session at no cost (an HIS
employee training colleagues) has no order: it skips the proforma, the
order and the attestation, and is never an exception on cost.

**Room (Δ6, For. 41).** Rooms are a small shared register (name, site,
capacity), not tied to one company so HIS and HTC bookings see each other.
A session or an induction session books a room for its dates; two
non-cancelled events cannot hold the same room at overlapping times; a head
count above capacity warns. A calendar view by room is the "shared calendar".

**Participants (Δ7, For. 23, 27, 42).** HR Training registers employees from
the needs (or directly). Each participant's manager gets a task "Confirm or
replace" due in 48 h, listing their team's participants; they confirm each
person or replace them with another team member. Reminder at the deadline,
escalation to HR Training the next day. The session reaches *confirmed* only
when every participant is confirmed (HR Training can confirm on a manager's
behalf, traced).

**Invitations (Δ8, For. 28, 45-46).** On *confirmed*, one calendar
invitation per session to the participants (the induction mechanism).
Accepting it is the acknowledgement; the registration shows "acknowledged"
from the attendee status. Not acknowledged 48 h after the invitation:
reminder to the participant. J-1 reminder to all. A participant who
declines does not leave the session by themself (For. 46 "no cancellation
possible"; the latest unsaved TO-BE edit says "no refusal"): their manager
and HR Training are alerted, and only the manager's replacement or HR
Training removes them. Cancelling a session cancels the invitation.

**Attendance.** HR Training marks attendance per participant (the event's
"attended"). An absentee without approved leave covering the session day is
flagged and their manager informed (For. 46: last-minute cancellations).
Attendance writes the training history line (the induction behaviour,
generalised to training sessions) and marks the participant's needs *done*.

**Hot evaluation (Δ9, For. 30, 47).** The morning after the last day,
attendees get the session's evaluation survey (a default "Training
evaluation" questionnaire HR can edit or replace per session), by email
link and in their Odoo inbox (staff without email, part 1); the attendance
sheet carries the QR code of the same survey. Answers
are anonymous to the trainer and the managers, readable by HR Training and
the HR manager.

**Report (Δ10, For. 33, 49).** 48 h after the session (setting), or as soon
as every attendee has answered, the report is generated: attendance rate,
response rate, average per question, overall satisfaction, comments. It is
a PDF on the session, sent to the HR manager (a "Review training report"
task: their validation) and to the director (information).

**Certificates and file (Δ11, For. 32, 50, Adm. 21-22).** HR Training
attaches each participant's certificate on their registration: it is filed
in the employee's file as a "Training certificate" document, visible to the
employee, and linked to the training history line. The session's "Training
file" tab lists every piece: proforma, technical sheet, CV, approval,
order, invoice, attendance sheet (PDF), evaluation report, certificates.
"Close" requires attendance recorded, the report generated, a certificate or
an explicit "no certificate" for each attendee, and the service attested.

**Cost per participant.** At close, the session cost (the order's untaxed
amount) is split equally over attendees and kept on the registration; it is
what turnover counts as "training received" (Rec. 44).

**Development plan.** A development action belongs to an employee: type
(training, mentoring, coaching, mobility, other), description, owner, due
date, status (open, done, cancelled), and its origin (mobility refusal,
retention interview, follow-up, quarterly plan, manual). Due-date reminder
to the owner. A *training* action creates a training need automatically.
Readable by the employee, Talent, the HR manager and the action's owner;
the employee's manager sees actions they own. This is the "plan de suivi" of
W2-09 Δ5 and Rec. 43, kept small: the category-based plans of Rec. 31 are
GPEC.

### 6.4 `his_hr_mobility`: internal mobility (W2-09)

**Request (Δ1, Rec. 33).** Types: promotion, transfer (another department),
job change. Fields by type: target job (promotion, job change), target
department (transfer; for the others it follows the job), motivation, wished
date. The employee submits their own; a manager may submit for a team member.
A company setting gives the request window (Rec. 33: "only during the annual
evaluation"); empty means open all year; outside the window, submission is
refused with the window's dates. Talent can create a request at any time.

**Smart Matching (Δ2, Rec. 34).** When a job request is approved with the
decision "recruit" or "mobility" for a staff position (the drawing's
"approved position to fill"), and every night for positions still open
(an approved request whose job still expects new people, `no_of_recruitment`
above zero), Odoo scores active employees against the job's required skills
with the `hr_recruitment_skills` formula and keeps those at or above the threshold
(setting, "to validate") as suggestions: employee, score, matching and
missing skills, seniority. Talent gets a task when new suggestions appear.
A position with no required skills shows "Define the position's skills to
get suggestions". Talent dismisses a suggestion or proposes it: a proposal
asks the employee first ("interested?", with a deadline) so the current
manager hears of it only once the employee agrees; an accepted proposal
becomes a mobility request at the study stage. Suggestions are visible to
Talent and the HR manager only.

**Study (Δ3).** Talent studies within a deadline: seniority (from the first
contract start) at least the minimum (12 months, setting), the internal CV
(skills and resume lines, contract reviews from Wave 1), the matching score
against the target job. Below the minimum seniority, Talent may go on only
with a written reason.

**Opinions (Δ4).** Talent sends the request to the current manager and to
the receiving manager (the target department's manager; when both are the
same person, one opinion). Each gives a favourable or unfavourable opinion
with a comment within a deadline; reminder, then escalation to Talent. Each
manager sees the request summary and writes only their own opinion.

**Proposal and decision (Δ5).** With the opinions in, Talent records the
proposal: favourable or not, with a reason. Unfavourable: the employee gets
a reasoned answer and a development action is created (Talent picks the
type: training, coaching, mentoring, other); the request closes. Favourable:
Talent proposes the conditions (job, department, effective date, wage,
within the salary grid when one exists, trial period if any) and the
director decides within a deadline (same reminder and escalation as job
requests). A director refusal follows the same reasoned answer and
development action.

**Amendment (Δ6, Rec. 35).** On approval, the amendment is generated from a
template (a new "Contract amendment: internal mobility" report beside Wave
1's renewal amendment: old and new job, department, wage, effective date)
and sent for signature through `his.hr.acknowledgement` (link, or signed
paper scan), expiring the day before the effective date. Not signed by then:
the change is not applied; Talent and the HR manager are alerted and choose
a new date or cancel.

**Position change (Δ7).** On the effective date (daily job), for a signed
amendment: a new contract version dated that day with the new job,
department, manager and wage (the Wave 1 trap: a version already dated that
day must be updated, not silently kept); the training history gets a
"Promotion / Transfer / Job change" resume line; the org chart follows the
manager; **roles by position follow the job**, so the old position's rights
go and the new ones come (tested with a user whose old role must
disappear). The signed amendment is filed in the employee file. The former
manager gets a draft job request (reason "replacement") for the vacated
position, to submit or cancel: "position released → job requests campaign".

**Access.** The employee: own requests and the answer, never opinions.
Managers: requests they are asked about (summary and their own opinion),
and requests they submitted. Talent, HR manager: all. Director: requests
awaiting or past their decision.

### 6.5 `his_hr_qvp`: quality of work life and retention (W2-10)

Two company switches, both **off by default** and labelled "to validate":
"QVP campaigns" and "Retention alerts". HR turns the first on once the
staff have been told what is collected and who reads it (Law 18-07
information duty), and the second once the profiling framework is validated
(Rec. 43). While off, nothing is sent and no signal is computed; the screens
and manual retention cases still work.

**Monthly QVP (Δ1, Rec. 39).** On the first day of each month (setting) a
campaign opens: every active employee with an account, except those in
their first month (they get the follow-ups), receives the QVP survey link
directly (email, and Odoo inbox for staff without email), never through the
manager. Default questionnaire (data, editable
by HR): about ten 1-5 questions (workload, manager support, recognition,
team climate, working conditions, growth, work-life balance, intention to
stay, overall satisfaction) and a free comment, introduced by a notice of
who reads the answers. Reminder after 7 days; the campaign closes on the
last day of the month. Each answer gets a score (percentage) and a colour:
green, yellow or red against two thresholds (setting).

Confidentiality, built and tested:
- The answers of the QVP survey are readable by Talent and the HR manager
  only. In core, a survey manager reads every answer of every survey (rule
  `[(1, '=', 1)]`) and survey users read their own surveys' answers, so the
  closing rule must be **global** (ANDed for everyone), not a group rule:
  it closes QVP answers to every other survey user or manager (Campus+,
  recruitment and training staff have survey rights) and to managers.
- The per-person result (score, colour) lives on a HIS record with the same
  restriction.
- Employees answer through their own link only; neither employees nor
  managers get the survey back office.

**Manager satisfaction (Δ1, Rec. 39).** The same day, each manager gets a
task "Rate your team for <month>" and a screen with one line per direct
report: a score from 1 to 5 and a concrete example (required). Editable by
the manager until the campaign closes, then locked. Readable by Talent and
the HR manager only; the employee never sees it. The latest score and the
year's average are shown on a restricted "Talent view" of employees (the
"digital org chart" of Rec. 39 and 41), never on the normal employee form.

**Team results (Δ2).** At campaign close, a snapshot per department: invited,
respondents, response rate, average score and colour, average per question.
**Fewer than five respondents (setting, minimum five): no score, no colour,
"not enough answers"**, and that department's answers are not shown in any
breakdown either. The traffic-light screen (department × month) is for
Talent, the HR manager and the director. A department red at close (and at
or above the minimum size) sends HR Training a task "Consider managerial
training for <manager>" (Rec. 38).

**Per-person indicators (Rec. 41, "later" in the sheet, built small).** The
Talent view shows per employee: last QVP colour, latest satisfaction score,
unjustified anomalies over the last three months (`his_hr_time`), open
development actions, open retention case. Sensitive; Talent and HR manager
only.

**Retention signals and cases (Δ3, Rec. 43).** With "Retention alerts" on,
at each campaign close each employee's signals for the month are counted:
own QVP red; "intention to stay" answered 1 or 2; manager satisfaction at or
below the low score (setting, 2); unjustified anomalies at or above a
threshold (setting, 3); a mobility request refused in the last six months.
At or above the signal threshold (setting, 2, "to validate"), a retention
case opens (unless one is already open) with the signals listed, and
Talent gets a task. The direct manager is informed that Talent will meet the
person, without the signals (Rec. 43: manager "informed"). Talent records the
interview: date, summary, and the solutions agreed (training, mobility, job
change, coaching, other), each becoming a development action; "mobility" or
"job change" also opens a mobility request draft. The HR manager follows the
actions to done ("Suivre la mise en œuvre"). Talent can open a case manually
at any time, switch or no switch.

**Follow-up gaps (W2-10 Δ6, "matching gaps → action plan").** On a 1, 3 or
6-month follow-up, Talent can add development actions in one click.

**Quarterly turnover (Δ4, Rec. 44).** After each quarter's end a report is
generated per company:
- headcount at start, at end and average; departures effective in the
  quarter (Wave 1 departures), by reason (resignation, end of fixed term,
  failed probation, other) and by main exit reason;
- turnover rate = departures / average headcount, overall and by
  department, by manager and by seniority band (bands: under 1 year, 1-3,
  3-5, over 5; setting);
- cost of each confirmed departure, with its parts shown: training received
  (sum of the person's registration cost shares over the last 24 months),
  recruitment cost of the replacement when recorded (an optional amount on
  the hiring), and a replacement estimate = monthly wage × a factor
  (setting, **empty by default**: the part is left out and the report says
  so until HR sets it).
The report is a PDF sent to the HR manager and the director. Talent writes
the analysis and proposed actions (lines: description, owner, due date,
optional employee); the director accepts or rejects each line; accepted
lines become the quarterly action plan the HR manager follows (an
employee-specific line becomes a development action). The fourth quarter's
report carries the year's totals (Rec. 44 "annual report").

**Exit reasons.** "Quality of work life" is added to the Wave 1 list (Rec.
42 names salary, manager, quality of work life, career, other).

### 6.6 Settings (all labelled "to validate")

| Setting | Default | Source |
|---|---|---|
| Plan exception approval deadline | 72 h | For. 22 |
| Participant confirmation deadline (managers) | 48 h | For. 27, 42 |
| Purchase order issue deadline (Finance) | 48 h | For. 25, 44 |
| Invitation acknowledgement reminder | 48 h after invitation | For. 28 |
| Hot evaluation sent | morning after the last day | W2-07 Δ9 (J+1) |
| Training report due | 48 h after the last day | For. 33, 49 |
| Cost tolerance before a session becomes an exception | 0 % | my call |
| Required session documents per provider kind | proforma, technical sheet, trainer CV (+ approval for schools) | For. 20, 38 |
| Yearly budget cap | none: required to submit the plan | For. 17 |
| Mobility request window | empty = open all year | Rec. 33 |
| Minimum seniority for mobility | 12 months | W2-09 Δ3 |
| Smart Matching threshold | 60 % | Rec. 34 "seuil à fixer"; my call |
| Mobility study, opinion, employee-interest deadlines | 5, 3, 5 working days | my call |
| Director decision deadline and reminder | same parameters as job requests | `his_hr_recruitment` |
| QVP campaigns / Retention alerts | off / off | Law 18-07, Rec. 43 |
| QVP send day, reminder, close | 1st, after 7 days, last day of month | Rec. 39 |
| Newcomers excluded from QVP | first month | my call (follow-ups cover them) |
| Colour thresholds | green ≥ 70 %, red < 50 % | my call |
| Minimum respondents for a team result | 5 | W2-10 Δ2 |
| Low satisfaction score | ≤ 2 of 5 | my call |
| Unjustified anomalies signal | ≥ 3 in the month | my call |
| Signals needed for a retention case | 2 | Rec. 43 "seuil à fixer"; my call |
| Seniority bands | < 1, 1-3, 3-5, > 5 years | my call |
| Replacement cost factor (months of wage) | empty | Rec. 44 |

Each default is listed in the module README with its source, as in part 1.

## 7. Testing

- Unit tests per module (`TransactionCase`, post_install, time frozen with
  `cls.startClassPatcher(freeze_time(...))`), full CI replay before each PR.
- Access tests with real users per role, at least: a manager cannot read a
  QVP answer, a team result, a satisfaction rating or a retention case; a
  survey user from another team (recruitment, Campus+) cannot read QVP
  answers; an employee sees only their own registrations, certificates,
  requests and development actions, never their satisfaction rating; a
  manager sees only their own opinion on a mobility request; the director
  sees team results but no individual answer; a team under five respondents
  shows no score anywhere.
- Flow tests: exception required outside the plan or budget; session cannot
  leave *documents* with a missing piece, or with an expired school
  approval; room overlap refused, including against an induction session;
  the order created from a session passes the Finance checks; decline does
  not remove a participant; attendance writes history and the certificate
  lands in the employee file; mobility below seniority needs a reason;
  unsigned amendment blocks the change; effective date swaps the roles;
  vacated position gets a draft job request; signals below threshold open
  no case; switches off send nothing; turnover rate and cost parts on a
  known data set.
- POS: a cashier without HR rights still opens the till (new
  `hr.employee` fields carry `groups=`).
- One end-to-end smoke on staging per PR on [FICTIF] accounts.

## 8. Rollout

1. PR 1 `his_hr_training`: install; HR Training enters themes, rooms,
   approved schools (with approval documents) and the HTC trainers; the
   holder for HR Training is already set (Wave 1). First plan entered by HR.
2. PR 2 `his_hr_mobility`: install; HR records required skills on the staff
   positions that matter (no suggestion without them); set the request
   window when the evaluation period is known.
3. PR 3 `his_hr_qvp`: install with both switches off; HR adapts the
   questionnaire, informs staff, then switches QVP on; retention alerts after
   the legal check. The first turnover report runs at the end of the current
   quarter (backfilled from Wave 1 departures).

## 9. Open points (do not block the build)

- Every "to validate" setting (section 6.6).
- Whether Finance's director threshold should apply to training orders
  already covered by the approved plan (today: it applies; the plan approval
  removes HR's per-session validation only).
- The Law 18-07 framework for QVP and retention signals (switches stay off
  until HR decides).
- The questionnaires' final wording (training evaluation, QVP).
- Whether team managers should see their own team's QVP result (not in the
  TO-BE; built closed).
- HTC as a separate Odoo company or a supplier only (built as a supplier).
- The annual evaluation, which the drawings treat as an input and Odoo
  Community does not provide.

## 10. Left to the builder

Model and field names; how the session status relates to Event's own
stages; the checklist mechanism (lines generated from the configured list or
computed); how the QR code is printed; the report layout; how suggestions are
stored and refreshed; the job that applies effective mobility changes and
how it reuses Wave 1's version helper; whether the turnover report is a
stored snapshot or recomputed (a snapshot is preferred: figures must not move
after the director has read them).

## 11. Calls made without Mohamed (review these)

1. One `event.event` type "Training" for both inter and intra, shared rooms
   with induction.
2. Training orders follow the Finance procedure unchanged, director
   threshold included.
3. Participants cannot decline themselves out of a session; only their
   manager or HR Training removes them (read from For. 46 and the unsaved
   "no refusal" edit of the training drawing).
4. Smart Matching = Odoo's skill formula, threshold 60 %; proposals ask the
   employee before the managers hear of it.
5. A development plan (actions per employee) as the shared "plan de suivi",
   without GPEC categories.
6. Manager satisfaction as a monthly grid, not a survey per person.
7. QVP campaigns and retention alerts off by default; team results hidden
   under five respondents; managers do not see team QVP results.
8. Turnover replacement-cost factor empty until HR sets it; training cost
   per participant = session cost split over attendees.
9. Annual evaluation not built; HR enters its outputs (needs, requests)
   directly.
