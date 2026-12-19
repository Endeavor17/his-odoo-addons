# HR annual evaluation (`his_hr_evaluation`)

Date: 2026-12-19. Sources:

- Akram's notes (Talent Acquisition & Career Specialist) on the Wave 2 TO-BE
  drawings, PDFs in `~/HR Processes/Wave 2/Akram/`, compared with the originals
  `~/HR Processes/Wave 2/RH_TOBE_06/08/09/10_*.drawio`. His note on the GPEC
  page: "The employee completes a self-assessment and the manager evaluates
  them, then makes recommendations on the actions to take. HR studies these
  recommendations and gives an opinion." His GPEC flow: Talent gives an
  opinion per employee, the HR Manager validates, the Direction decides, the
  manager is told, "everything goes into the internal CV".
- The drawings that treat the evaluation as an input: W2-08 GPEC ("Fin de
  l'évaluation annuelle" starts it), W2-09 mobility ("déposé lors de
  l'évaluation annuelle", Talent studies "ancienneté, évaluations, CV
  interne"), W2-07 training (needs come from the evaluation).
- The part 2 design (`2026-12-02-hr-wave2-part2-talent-design.md`), which left
  the annual evaluation out: "Odoo Community does not provide it; HR enters its
  outputs directly" (§ 9, call 9).

Mohamed asked for this design without a conversation (2026-12-19: "do not
prompt me, go non-stop, merge and deploy on staging"). Every call below is
mine unless a source is cited; section 10 lists them.

## 1. Why

There is no annual evaluation in Odoo: Community has no Appraisals and the
Wave 1 decision keeps Enterprise out. Today the evaluation is a paper or Word
form, so its results never reach the processes that need them: training needs
are typed in by hand, mobility requests are not tied to an evaluation, and the
future GPEC has no data to start from (W2-08 Δ9 "GPEC impossible without
centralised data").

The evaluation is the yearly source of the talent loop already built in part 2:
it produces development actions (which become training needs), mobility
leads, and the record that GPEC, mobility and contract reviews read.

## 2. What already exists and is reused

| Need | Already built | Where |
|---|---|---|
| Development plan per employee; a training action becomes a training need | `his.hr.development.action` (kinds training, mentoring, coaching, mobility, other; origin selection) creates `his.hr.training.need` (source `development`) | `his_hr_training` |
| Mobility requests, studied by Talent with "evaluations" | `his.hr.mobility.request` | `his_hr_mobility` |
| Review one month before the end of a trial or fixed-term contract, escalation, HR Manager decides alone (Akram's "one month before the end of the contract" rule) | `his.hr.contract.review` | `his_hr_lifecycle` |
| (Not reused) signature by link, `his.hr.acknowledgement` | Its PDF is rendered at request time, it captures no agree/disagree, and its `document` field is readable by HR Payroll: an evaluation PDF there would leak ratings. The evaluation is signed in Odoo or on paper instead (5.4). | `his_hr_dossier` |
| Who holds an HR role in a company | `res.company._his_hr_user("head" / "talent" / "director" / "admin")` | `his_hr_dossier` |
| "To do" list of every HR task | `mail.activity` on models listed in `HR_KINDS` | `his_hr_space` |
| Internal CV, read by all staff | `hr.resume.line` (only neutral lines are written there, see contract review) | `hr_skills` |
| HR look | `o_his_ui` classes (`his_hr_base/static/src/his_ui.scss`), English source + `fr.po` + `ar.po` | `his_hr_base` |

## 3. Goals, non-goals, anti-goals

Goals:

1. One yearly campaign per company: HR prepares the list, launches it, and
   follows progress per department.
2. Each employee writes a self-assessment; the manager then evaluates them
   during an interview and writes recommendations (Akram).
3. Talent gives HR's opinion on each recommendation; the HR Manager validates
   (Akram), one by one or several at once.
4. Validated recommendations go straight into the processes that exist:
   development actions (training ones become training needs), mobility leads
   for Talent.
5. The employee reads the final evaluation, may comment and disagree, and
   signs it; the signed PDF stays on the evaluation.
6. Objectives set this year are reviewed next year.
7. The mobility request and the contract review show the employee's latest
   evaluation (W2-09 "Talent studies evaluations"; contract renewal).
8. HR sees ratings side by side per department and per manager, so one strict
   or lenient manager stands out (my addition to Akram's flow, for GPEC).

Non-goals (next module, GPEC W2-08, or later):

- The Director's decisions on pay incentives and the GPEC categories
  (performance × potential), calibration meetings and the GPEC table. The
  evaluation records the manager's confidential recommendations on incentive
  and contract renewal and HR's opinion on them; GPEC decides.
- Skill-gap scoring against the job's required skills (GPEC Δ2) and level
  tests (GPEC Δ3).
- Job description fields (KPIs, autonomy level, career prospects): GPEC.
- 360° feedback from peers, continuous feedback, mid-year review.
- Academic teachers paid per hour (`his_hr_academic`): they are not
  `hr.employee` evaluations here; salaried teachers are employees and are in.

Anti-goals (it fails even if it works when):

- An employee reads the manager's assessment before it is final, or ever reads
  the confidential recommendations (incentive, contract renewal) or HR's
  opinion.
- A colleague learns another person's rating (the internal CV is read by all
  staff: no rating goes there).
- A manager sees other teams' evaluations, or edits after submitting.
- The evaluation creates a second training-need or mobility circuit instead of
  feeding the existing ones.

## 4. Approaches considered

1. **Survey-based** (like the contract review and follow-ups): one survey for
   the employee, one for the manager. Cheap to start, but a survey cannot show
   the self rating next to the manager's rating per criterion, cannot carry
   last year's objectives, and recommendations would need parsing out of
   answers. Rejected.
2. **OCA appraisal module.** No maintained Odoo 19 OCA module covers
   self + manager + recommendations; adding an external dependency for a flow
   this specific to HIS is not worth it. Rejected.
3. **A dedicated model** with criterion lines (self and manager columns),
   objective lines, recommendation lines and a confidential part.
   **Chosen**: it fits the two-column form, the routing to existing models,
   and the access rules the anti-goals need.

## 5. The flow

```
HR Manager / Talent       Employee              Manager                Talent            HR Manager
Campaign: prepare list -> Self-assessment  ->   Interview + evaluation -> HR opinion  ->  Validate
          launch          (deadline 1)          + recommendations          (deadline 3)    (one or many)
                                                (deadline 2)                                  |
                          Read, comment, sign <-------------------------------------------- Shared
                          -> Done (PDF kept, neutral CV line)        Recommendations routed ---'
```

States of an evaluation: `draft` (on the prepared list, not sent) → `self`
(employee writes) → `manager` (manager writes) → `hr` (Talent's opinion) →
`validation` (HR Manager) → `shared` (employee reads and signs) → `done`;
`cancelled` from any state before `shared` (employee left, removed from the
campaign).

### 5.1 Campaign

`his.hr.evaluation.campaign`: name, year, company, period covered (dates),
three deadlines (self-assessment, manager, HR opinion), state `draft` →
`running` → `closed`.

- **Prepare the list** (draft campaign): creates a `draft` evaluation for each
  active employee of the company whose first contract date is at least
  N months before the end of the period (setting, default 3, "to validate"),
  and who is not in a probation period at launch (the contract review covers
  them). HR removes people from the draft list (function accounts such as
  "Caisse POS" are `hr.employee` too) and may add employees by hand.
  Preparing twice adds only the missing ones.
- **Launch**: every `draft` evaluation goes to `self`, or straight to
  `manager` when the employee has no active user account. The evaluator is
  fixed then (5.3). Activities go to employees and to evaluators of
  evaluations that skip the self-assessment.
- **Close**: allowed once no evaluation is in `self`, `manager`, `hr` or
  `validation`; evaluations still `shared` keep waiting for a signature.
- One campaign per company and year (constraint).
- Progress: counts per state on the campaign; a pivot of evaluations by
  department × overall rating, and by evaluator × overall rating (goal 8).

### 5.2 Content of an evaluation

- **Criteria lines**, created at launch from the active criteria list
  (`his.hr.evaluation.criterion`, configured by HR, seeded with six: quality
  of work, reliability and deadlines, teamwork, communication, initiative,
  mastery of the job). A criterion flagged "managers only" (seeded: people
  management) is added only for employees who manage someone.
  Each line: self rating + self comment, manager rating + manager comment.
- **Objective lines**: `review` lines are last year's objectives (copied at
  launch from the `next` lines of the employee's previous `done` or `shared`
  evaluation), rated by both; `next` lines are written by the manager for the
  coming year (description + measure of success).
- **Scale** (all ratings): 1 Insufficient, 2 Needs improvement,
  3 Meets expectations, 4 Exceeds expectations. Four levels, no middle.
- **Employee part**: achievements, difficulties, career wish (stay in my job /
  promotion / transfer / job change) with a comment, training wishes.
- **Manager part**: interview date (required to submit), overall rating
  (required), strengths, areas to improve, recommendations.
- **Recommendations** (`his.hr.evaluation.recommendation`, visible to the
  employee once shared, with their status): kind training / coaching /
  mentoring / mobility / other, description, training theme (required for
  training, as on the development action). HR sets "kept" or not. No HR
  comment on the line (the line is read by the employee and the evaluator).
- **Confidential part** (`his.hr.evaluation.private`, one per evaluation,
  created at launch; evaluator and HR, never the employee): the manager's
  recommendation on an incentive (none / financial / recognition) with a
  comment, on contract renewal (renew / do not renew / no opinion) with a
  comment, and the reasons of every return to the manager (5.4 step 3).
  GPEC reads it.
- **HR review** (`his.hr.evaluation.review`, one per evaluation, created at
  launch; HR only, never the employee nor the evaluator): Talent's overall
  opinion and HR's comments on the recommendations.
- Both parts are reached from the evaluation by a many2one and opened by a
  button; their fields are never copied onto the evaluation (a `related`
  field reads in sudo and would leak them).
- **Employee final part**: agrees / disagrees, comment, signed on, signed by,
  and the signed PDF (or the paper scan).

### 5.3 Who evaluates

The evaluator is the user of the employee's manager (`parent_id.user_id`),
fixed at launch. Without one, or if that user is the employee: the HR Manager
holder; if the employee is that person: the Director holder.

Nobody acts on their own evaluation as HR: the HR opinion is given by any
Talent-group member who is not the employee (the task goes to the Talent
holder, or to the HR Manager holder when the Talent holder is the employee);
validation is done by an HR Manager who is not the employee, or by the
Director (the task goes to the Director holder when the HR Manager holder is
the employee). The Director may validate any evaluation. HR (HR Manager or
Talent) can change the evaluator while the evaluation is in `self` or
`manager` (the manager left, a new one arrived); the new evaluator gets the
activity.

### 5.4 Step by step

1. **Self** (employee): fills the criteria self columns, review objectives
   self ratings, and the employee part; **Submit** → `manager`. All self
   ratings are required to submit. At the self deadline, a daily job moves
   unsubmitted evaluations to `manager` with a note "self-assessment not
   submitted" (the manager can still evaluate).
2. **Manager**: sees the self-assessment, holds the interview, fills the
   manager columns, next objectives, recommendations and the confidential
   part; **Submit** → `hr`. Required: every manager rating, the overall rating,
   the interview date. One reminder 3 days before the manager deadline (the
   activity's own deadline); on the day after the deadline, one activity to
   the HR Manager holder ("late evaluation").
3. **HR opinion** (Talent): marks each recommendation kept or not, writes
   comments and the overall opinion on the HR review; **Send for validation**
   → `validation`. Talent or the HR Manager can **Return to the manager** from
   `hr` or `validation`, with a required reason stored on the confidential
   part (the evaluator reads it; the employee never does). The chatter gets
   only neutral messages ("returned to the manager"), and only the state is
   tracked: the chatter is read by everyone who reads the evaluation.
   In `validation` the HR Manager may still change "kept" and the HR review
   (he holds the Talent rights); there is no return to `hr`.
4. **Validation** (HR Manager): **Validate**, from the form or on several
   evaluations from the list. Validation:
   - creates one `his.hr.development.action` per kept recommendation
     (origin "Annual Evaluation"), owner: the evaluator for coaching,
     mentoring and other; the Talent holder for mobility; the HR Training
     holder for training (the existing code turns it into a training need);
     due date: the end of the next campaign period's first quarter
     (3 months after validation, my call);
   - moves to `shared`, gives the employee an activity "Read and sign your
     annual evaluation" (employees with an account), and notifies the
     evaluator by a neutral message (Akram: "the manager is told").
5. **Shared** (employee): reads everything except the confidential part and
   the HR review (recommendations show kept / not kept), picks agree /
   disagree (required), may comment, and **Signs** in Odoo: the PDF is
   rendered then (it includes the choice and the comment), kept on the
   evaluation, state `done`, and a neutral line "Annual evaluation <year>"
   goes on the internal CV (no rating: the CV is read by all staff, as for the
   contract review). "Disagree" gives the HR Manager holder an activity to
   follow up (no new flow).
   **On paper**: for employees without an account, or who have not signed
   within N days (setting, default 10; a daily job then gives HR
   Administration an activity), HR Administration prints the PDF (with an
   empty agree / disagree box and comment area), has it signed, uploads the
   scan and presses **Signed on paper**: state `done`, same CV line, and the
   agree / disagree choice is left "not stated" (it is on the scan).

### 5.5 Links from other processes

- **Mobility request** (`his_hr_mobility`): shows the employee's latest
  `shared`/`done` evaluation (overall rating, link) to Talent, the HR Manager
  and the Director. Managers giving an opinion and the employee do not see it.
- **Contract review** (`his_hr_lifecycle`): the HR Manager sees the latest
  evaluation (overall rating, link) and its confidential contract-renewal
  recommendation. The review is read by all of HR and the management line,
  so these are computed fields (computed in sudo) with `groups=` (Talent /
  Director on the mobility request, HR Manager on the contract review), never
  `related` fields, and they stay empty when the employee is the reader.
- **My Space** (`his_hr_space`): evaluation and campaign tasks appear in
  "To do" (`HR_KINDS` gets the two models), labelled "Annual evaluation".
  No new tile.

## 6. Access

| Who | Evaluations (and their lines) | Confidential part | HR review |
|---|---|---|---|
| Employee (own) | read in `self`, `shared`, `done`; write self columns and employee part in `self`, final fields in `shared` | never | never |
| Evaluator | read from `manager` on (not `draft`/`self`: no peeking at a draft self-assessment); write manager columns, objectives, recommendations in `manager` only | read/write in `manager`, read after | never |
| Talent | all of the company except their own; write "kept" in `hr` | read (not own) | read/write in `hr` (not own) |
| HR Manager | all except own; "kept" in `hr`/`validation`; validate | read (not own) | read/write in `hr`/`validation` (not own) |
| Director (HR) | read all except own; validate | read (not own) | read (not own) |
| HR Administration | read `shared`/`done` except own; upload the paper scan | never | never |
| HR Payroll, HR Training, others | nothing (beyond their own evaluation) | never | never |

Rules are record rules on the evaluation and the same domain on its lines
(criteria, objectives, recommendations) so a readable evaluation has only
readable lines (the Odoo 19 one2many trap: rules do not filter o2m reads).
Every HR rule carries "not my own evaluation" (`employee_id.user_id != user`).
The confidential part and the HR review are separate models reached by a
many2one from the evaluation (a many2one displays its name in sudo, so no
crash for those who cannot read them; the buttons are hidden for them).
Writes are checked in `create()` / `write()` / `unlink()` of EVERY model
(evaluation, each line model, confidential part, HR review) by actor, state
and field, as in the contract review: the employee writes only self columns
in `self`, cannot create or delete lines; the evaluator writes only manager
columns and creates/deletes objectives (`next`) and recommendations in
`manager`; HR writes only "kept". State fields move by buttons only (sudo),
guarded on `env.su`, never on a context key. A user who is both the employee
and an evaluator of others gets each rule for its own records only.

Every transition closes the activities of the step it leaves (the employee
loses read access when `self` ends: an open activity would open an access
error from "To do").

The evaluator's progress before `manager` comes from counts on the campaign
read in sudo ("3 of 5 self-assessments submitted"), not from reading the
records.

## 7. Settings (company, "to validate")

- Minimum seniority at the end of the period: 3 months.
- Days the employee has to sign before HR is told: 10.

Campaign deadlines are set per campaign.

## 8. Screens

All in the `o_his_ui` style, English source, French and Arabic translations,
checked rendered at 1440×900 and 390×844.

- Menu HR Files > Talents > Annual Evaluations (campaigns, evaluations,
  criteria for HR Manager/Talent), and "My team's evaluations" for evaluators.
- Evaluation form: header with state, employee, evaluator, campaign;
  criteria as an editable list with two column pairs (self, manager); tabs
  Objectives, Recommendations, Employee, Confidential (button to the
  confidential part, visible to evaluator and HR), Signature.
- Campaign form: dates, buttons, counts per state, buttons to the two pivots.
- PDF "Annual Evaluation" (QWeb, the employee's language, French and Arabic):
  everything the employee may read, plus their comment and signature line.

## 9. Tests (module tests, TDD per task)

Campaign preparation (eligibility, probation, re-prepare), launch with and
without account, evaluator fallbacks, each state transition and its required
fields, the self-deadline job, the late-manager activity, return to manager,
batch validation and the routing (one action per kept recommendation, owners,
training → training need), signature in Odoo (PDF, CV line without rating),
signature by acknowledgement, objective carry-over, and the access matrix of
section 6 read by each role (including the employee who is also an evaluator,
the o2m read of lines, and the confidential part never readable by the
employee). Then a full CI replay, a rendered check of the screens and the
PDF, and a staging smoke per role.

## 10. Calls made without the user (to review)

1. Dedicated model, not survey (section 4).
2. Four-level scale with no middle.
3. Six seeded criteria + one for managers; HR edits the list.
4. Self-assessment first, manager after (Akram's order); the manager cannot
   read the draft self-assessment.
5. Missed self deadline does not block: the manager evaluates anyway.
6. Incentive and contract-renewal recommendations are confidential and
   decided in GPEC, not here.
7. Talent gives HR's opinion, the HR Manager validates (Akram); no Director
   step in the evaluation itself.
8. Kept recommendations become development actions with fixed owners and a
   3-month due date.
9. Signature in Odoo for account holders; paper + scan for the others; no
   signature link by email (its PDF would be readable by Payroll).
12. HR staff never act on their own evaluation; fallbacks: HR Manager gives
    the opinion for the Talent holder, the Director validates for the HR
    Manager holder.
13. Recommendations show kept / not kept to the employee; HR comments stay in
    the HR review; "disagree" only gives the HR Manager a follow-up task.
14. The HR Manager can still change "kept" and the HR review in
    `validation`; there is no return from `validation` to `hr`.
10. Neutral CV line, no rating (Akram wanted "everything in the CV"; the CV is
    read by all staff).
11. Eligibility: 3 months' seniority, not in probation, list editable by HR.

## 11. Left to the builder

Field and view names, the pivot measures, how the "managers only" criterion
detects a manager (`child_ids` non-empty is fine), the PDF layout, the cron
schedule (daily), and the reminder wording.
