# HR workforce and skills planning: GPEC (`his_hr_gpec`)

Date: 2026-12-20. Sources:

- The TO-BE drawing W2-08 `~/HR Processes/Wave 2/RH_TOBE_08_GPEC.drawio`
  (Δ1-Δ9, AS-IS tasks 27-32, 36, 37).
- Akram's notes on it (`~/HR Processes/Wave 2/Akram/GPEC 1.pdf`), 2026-12-19:
  - Talent, "after reading the annual evaluation, the results of the level
    test and the HR Manager's validation, gives an opinion: training,
    coaching, internal mobility, financial or moral incentive, or contract
    non-renewal, and submits it to the Direction. The manager is then told
    the final decision. Everything goes into the internal CV."
  - "Every employee will have a job description, KPIs, a clear scope of
    responsibilities, an autonomy level suited to the job, and career
    prospects with a professional development plan."
  - "The manager suggests changes to an employee's missions, with the
    reasons."
  - "The level test can be taken in person. Its results go into the internal
    CV."
  - He wrote "I don't understand" next to the calibration meeting, the
    batch validation per department and the reminders/history box. The user
    said on 2026-12-19 to ignore those notes.
- The annual evaluation (`his_hr_evaluation`, PR #175). Its spec named GPEC as
  the place where the confidential incentive and contract-renewal
  recommendations, the categories and the job-description fields are decided.

The user asked for this design without a conversation (2026-12-20: "start
GPEC design, non-stop to staging"). Every call below is mine unless a source
is cited. Section 11 lists them.

## 1. Why

The evaluation gives a rating per person, but nobody uses the ratings
together yet. The drawing's own diagnosis is Δ9 "GPEC impossible without
centralised data". Today Talent compares Word files by hand (Δ2), builds
categories by hand (Δ4), and gathers opinions and validations one employee
at a time (Δ6). The Director's decisions are not written down, and they do
not reach the yearly needs campaign.

GPEC is the yearly step after the evaluation. It turns evaluations, skills
and planned departures into:

- one category and one follow-up plan per person;
- department decisions (recruit, train, move, reorganise) taken by the
  Director on a table per department;
- new entries in the processes that already exist (development actions and
  training needs, the headcount plan behind job requests, contract reviews).

## 2. What already exists and is reused

| Need | Already built | Where |
|---|---|---|
| Performance per person, the manager's confidential incentive and renewal recommendations, career wish | `his.hr.evaluation` (`overall_rating`, `career_wish`), `his.hr.evaluation.private` | `his_hr_evaluation` |
| Follow-up plan: training, coaching, mentoring, mobility actions with an owner, a due date and a due reminder (Δ8 reminders) | `his.hr.development.action`; a training action creates a `his.hr.training.need` (Δ7) | `his_hr_training` |
| Department-level training needs | `his.hr.training.need` (department, headcount, theme, source) | `his_hr_training` |
| Required skills per job, employee skills, matching score (Δ2) | `hr.job.current_job_skill_ids`, `hr.employee.current_employee_skill_ids`, `hr.job._his_matching_score()`, threshold `his_hr.mobility_match_threshold` | `hr_skills`, `his_hr_mobility` |
| Yearly needs campaign: a job request inside the plan goes ahead, outside the plan it goes up to the Director | `his.hr.headcount.plan` (year, job, planned) read by `his.hr.job.request` | `his_hr_recruitment` |
| Contract end, review one month before it, HR decides alone if the manager is late (Akram's "one month before the end of the contract" rule) | `his.hr.contract.review` | `his_hr_lifecycle` |
| Planned departures | `his.hr.departure` (effective date, state) | `his_hr_lifecycle` |
| Online test | `survey.survey` with scoring, `survey._create_answer()` as the contract review and the departure use it | `survey` |
| HR role holders, "To do", HR look | `res.company._his_hr_user()`, `HR_KINDS` in `his_hr_space`, `o_his_ui` | `his_hr_dossier`, `his_hr_space`, `his_hr_base` |
| Job description | Only one global template with versions (`his.hr.job.description`, W2-06) and the website text `hr.job.description`. **Nothing per job.** | `his_hr_recruitment` |

## 3. Goals, non-goals, anti-goals

Goals:

1. **Job sheets (Δ1, Akram).** Each job has a versioned sheet: missions, KPIs,
   scope, autonomy level, career prospects, development path. The manager
   proposes a change with its reason, Talent validates it, and the history
   keeps date, author and reason. Talent sees the missions side by side per
   department.
2. **One GPEC campaign per company and year,** started from a closed or
   running evaluation campaign. It covers each employee whose evaluation
   is validated (`shared` or `done`).
3. **A review per employee (Δ2-Δ5).** Performance comes from the
   evaluation. Talent sets the potential, and the system proposes the
   category from a performance × potential grid. Skill gaps against the job
   are computed. An optional level test can be taken online or in person.
   Talent's opinion and the proposed actions (Akram's list) sit on the same
   screen.
4. **Calibration then validation per department (Δ6).** Talent and the
   department manager meet once per department and adjust the reviews.
   The HR Manager then validates the whole department in one click.
5. **The Director decides (Akram, Δ9).** For each department, the Director
   sees the GPEC table and the reviews and approves or rejects each proposed
   action. The Director also records department decisions: recruitment,
   training, mobility, coaching, reorganisation.
6. **Routing.** Approved decisions go into the existing circuits:
   - development actions; training ones become training needs (Δ7);
   - department training needs;
   - headcount plan lines for next year, so the managers' job requests are
     inside the plan ("→ annual needs campaign");
   - the contract review, for "do not renew";
   - tasks to the HR Manager for incentives.

   The manager is told (Akram).
7. **History (Δ8).** Each review shows last year's category. HR sees an
   employee's category history from the employee form.
8. **Side by side across departments** (my addition, carried over from the
   evaluation spec). The HR Manager and the Director see the grid of every
   department before deciding, so a department where everyone is a "star"
   stands out.

Non-goals:

- Re-testing after training (Δ7 "n°37 later").
- Changes to mobility (manager consulted after the two others, amendment or
  new contract, People Review window) and the Director's grouped reminder
  for job requests. These are separate small changes, and they wait for
  HR's policy answers.
- Paying the incentive: the Director's decision gives the HR Manager a task;
  the pay change goes through the contract version and PC Paie as today.
- A Metabase dashboard. Odoo pivots and lists are enough here.
- Teachers paid per hour (`his_hr_academic`), as in the evaluation.
- Automatic skill updates from a test result. Talent updates the skill
  level on the employee form, as today.

Anti-goals (the module fails even if it works when):

- **The employee sees their own potential, category or Talent's opinion,**
  or a colleague sees anyone's category. Nothing of the review goes on the
  internal CV, which all staff read. (An online level test shows its own
  score to the person who took it, as any Odoo scored survey does: accepted,
  call 17.)
- A manager sees reviews outside their department, their own review, or the
  evaluation's confidential part, HR's review, the incentive and
  non-renewal lines, Talent's opinion or the test result through the GPEC
  review.
- HR staff act on, or read, their own review, or a department sheet or table
  line that contains it (a one-holder job line would show their category).
- A second circuit is built for training needs, development actions or job
  requests instead of feeding the existing ones.
- A department decision "recruit" opens a job position or publishes it.
  It only plans the headcount; the manager still files the job request.

## 4. Approaches considered

1. **Fields on the evaluation** (potential and category on
   `his.hr.evaluation`, the Director's decisions on the confidential part).
   This has the fewest models. But the evaluation is read by the employee,
   so every field would need its own `groups=` and write guard, the batch
   per department has no home, and the GPEC table and the department
   decisions have no place to live. Rejected.
2. **An OCA module** (`hr_skill_*`, the old `hr_talent_*`). None covers
   calibration, a performance × potential grid or the Director's decisions
   on Odoo 19. Rejected, for the same reason as for the evaluation.
3. **A dedicated module** with a campaign, one review per department and
   one per employee, actions and department decisions as lines, and a
   stored GPEC table. Job sheets go in the same module (they are GPEC Δ1).
   **Chosen.**

## 5. Job sheets (Δ1)

`his.hr.job.sheet`, one record per version of a job's sheet:

- `job_id`, `version` (numbered per job), `state`:
  - `draft`: being written;
  - `proposed`: waiting for Talent;
  - `current`: one per job;
  - `superseded`;
  - `refused`.
- Content (the fields from Akram's list):
  - `missions` (html);
  - `kpis` (html);
  - `scope` (text);
  - `autonomy`: Executes under supervision / Autonomous on own tasks /
    Autonomous and coordinates others / Sets direction;
  - `career_prospects` (text);
  - `development_path` (text).
- Trace: `reason` (required for a proposal), proposed by and on, validated
  or refused by and on, refusal reason.

Flow:

- **Talent** writes and validates directly. The first sheet of a job, or
  any change Talent makes, becomes `current` at once. The previous version
  is superseded.
- **A manager** opens their team's jobs and presses **Propose a change**.
  A team's jobs are those held by an employee whose `parent_id.user_id` is
  the manager, or whose department the manager runs. This copies the
  current version into a `draft`. The manager edits it, writes the reason
  and presses **Submit**: it becomes `proposed`, and the Talent holder gets
  a task. Talent presses **Validate** (it becomes current, the old one is
  superseded, and the proposer gets a neutral message) or **Refuse** (with a
  reason; the proposer gets a message).
- **Reading:** every employee reads the `current` sheets. A job sheet is
  not confidential, and the employee should read their own. Drafts and
  proposals are read only by their proposer and Talent. Superseded and
  refused versions are read by Talent and by the job's managers (history).
- **Missions per team (Δ1):** a list of current sheets grouped by
  department, with the number of holders per job, for Talent.
- `hr.job` gets a "Job Sheet" smart button (current version + history).

Writes are checked in `create()` / `write()` / `unlink()` by actor and state,
as in the evaluation: the proposer edits content only in `draft`, Talent
edits in `draft`, `proposed` and `current`, and states move by buttons
(sudo). Each validated version is kept: no write on `superseded`.

## 6. The GPEC cycle

### 6.1 Campaign

`his.hr.gpec.campaign`:

- company, year;
- `evaluation_campaign_id` (same company, required);
- three dates: calibration done by, validation by, decisions by;
- state `draft` → `running` → `closed`.

One campaign per company and year (constraint).

- **Prepare** (Talent or HR Manager, in `draft`, can be repeated: it only
  adds the missing records):
  - one `his.hr.gpec.review` per employee with a `shared` or `done`
    evaluation in the evaluation campaign;
  - one `his.hr.gpec.department` per department of those employees. Three
    placement rules decide which sheet a review joins:
    - **A department's manager** (`department.manager_id`) joins the sheet of
      the parent department, or the "Management" sheet when there is none.
      Nobody then calibrates a sheet that contains their own review.
    - **HR staff** (members of the Talent group, which the HR Manager group
      includes) join one sheet, "HR team". The Director runs it (6.4).
    - **An employee with no department** joins a "No department" sheet.

    A sheet's `department_id` is empty for "Management", "HR team" and "No
    department". `kind` (`department` / `management` / `hr` / `none`)
    names them, and `director_run` is true for `management` and `hr`.
    The HR rule comes first, then the manager rule;
  - proposed action lines from the evaluation's confidential part: a
    `financial` or `recognition` incentive gives a line of that kind, and
    "do not renew" gives a `non_renewal` line (only when the contract has an
    end date; otherwise the comment goes into Talent's opinion). The
    Director thus decides what the evaluation spec left to GPEC.

  Left out: employees no longer active, and the Director holder (nobody
  above them decides).
- **Launch** sets `running` and gives the Talent holder one task per
  department, due on the calibration date.
- **Refresh table** rebuilds the GPEC table (6.5). It also runs on each
  department's move to `decision` (which counts proposed non-renewals) and
  at **Decide** (which counts only the approved ones).
- **Close** works once every department is `done`.
- Pivots: reviews by department × category; performance × potential (the
  9-box) for the whole company, filterable by department (goal 8).

### 6.2 Grid and categories

- `his.hr.gpec.category`: name, sequence, colour, description, suggested
  follow-up (text). HR Manager edits it.
- `his.hr.gpec.grid`: 12 cells, performance 1-4 (the evaluation's scale) ×
  potential low / medium / high → category. HR Manager edits the mapping.

Seeded ("to validate", as the drawing says "categories and scales to
validate"):

| Performance \ Potential | Low | Medium | High |
|---|---|---|---|
| 4 Exceeds expectations | Solid contributor | High potential | Star |
| 3 Meets expectations | Solid contributor | Solid contributor | High potential |
| 2 Needs improvement | At risk | To develop | To develop |
| 1 Insufficient | At risk | At risk | To develop |

### 6.3 Review per employee (`his.hr.gpec.review`)

Set at preparation:

- campaign, department sheet, employee, job, department;
- the evaluation used (`evaluation_id`);
- `performance`: a stored copy of the evaluation's overall rating;
- the career wish (stored copy).

The department manager reads these two copies (section 7): they come from
the evaluation that the manager, or a manager in the same line, wrote.

Talent fills:

- `potential` (low / medium / high), with the help text "learning speed,
  ambition, range of jobs the person could hold";
- `category_id`: proposed from the grid when the potential is set (Δ4).
  Talent may change it, and a different category needs a comment
  (`category_comment`);
- `opinion`: Talent's opinion (Akram);
- the level test (Δ3, optional): `test_needed`; `survey_id` (a survey with
  scoring); **Send test**, which creates the answer for the employee's user
  or work email and sends the survey invitation; `test_score`, read from the
  answer's `scoring_percentage` once it is done; or `test_in_person` plus a
  result typed in (`test_result`). The result stays on the review (anti-goal:
  no score on the CV). Talent updates the skill level on the employee by
  hand if the test changes it;
- **proposed actions** (`his.hr.gpec.action` lines, Δ5, Akram's list): kind
  training / coaching / mentoring / mobility / financial incentive /
  recognition / contract non-renewal / other, a description, and a training
  theme (required for training, as on the development action). "Contract
  non-renewal" is refused when the employee's current contract has no end
  date.

Computed, read in sudo, shown to HR and the Director only (`groups=`, never
`related`):

- skill gaps (Δ2). This uses the training module's definition
  (`his_hr_training/models/his_hr_training_need.py`, the job-skill gap job):
  a required skill of the job is either missing from the employee or below
  its level. Three things are stored at preparation and on **Refresh** (the
  table counts them):
  - `gap_skill_ids`;
  - `gap_state`: `gap`, `ok`, or `unknown` when the job has no required
    skills. `unknown` is not counted as a gap;
  - the matching score (`_his_matching_score`), shown as information only;
- the employee's open development actions (kind, description, owner, due
  date), from the evaluation's routing and elsewhere. Talent sees them
  before proposing, so the same action is not proposed twice. This is a
  display, not a block (call 18);
- the evaluation's confidential recommendations (incentive, renewal and
  their comments) and the HR opinion of the evaluation;
- last year's category (Δ8).

### 6.4 Department sheet (`his.hr.gpec.department`) and its steps

States: `prepare` → `calibration` → `validation` → `decision` → `done`.

1. **Prepare** (Talent): fills the reviews. **Ready for calibration** needs
   a potential and a category on every review. The department manager
   (`department.manager_id.user_id`) gets a task "GPEC calibration meeting
   for <department>" with the calibration date.
2. **Calibration** (Talent with the department manager, Δ6): the meeting
   date and short minutes (`calibration_notes`) are entered on the sheet.
   Talent adjusts reviews and actions during or after the meeting. From
   this step the department manager reads the department's reviews (not
   their own), but never their confidential evaluation fields. **Submit for
   validation** (Talent) needs the meeting date.
3. **Validation** (HR Manager, Δ6): **Validate** the whole department in one
   click, from the form or on several departments from the list. It can
   also **Return to calibration** with a reason, kept in the chatter
   (neutral wording) and on the sheet.
4. **Decision** (Director, Δ9): on the department sheet, the Director sees
   the GPEC table lines of the department and opens the reviews. On each
   proposed action the Director sets approved / rejected (**Approve all**
   sets the remaining ones to approved). The Director adds department
   decisions (6.6) and presses **Decide**, which needs every action decided.
5. **Done**: routing (6.7). The department manager gets a neutral message:
   "The GPEC decisions for <department> are final; the actions you own are
   in your team's development plans."

**Director-run sheets** ("HR team" and "Management", `director_run`): the
Director does every step: fills the reviews, holds the calibration with the
HR Manager or alone, and validates and decides. HR staff never read these
sheets, their reviews or their table lines. A Talent or HR Manager who
manages a department joins "HR team", so this covers them too.

For the "No department" sheet, the calibration has no department manager,
and Talent records it with the date alone.

Each transition closes the activities of the step it leaves. Every task has
the campaign date of its step as its deadline, so a late step shows red in
"To do". There is no escalation job (my call).

### 6.5 GPEC table (Δ9, `his.hr.gpec.table.line`)

The table is stored and rebuilt by **Refresh table**. The Director decides
on a frozen picture; a moving SQL view would change under them. Each
active employee (Director holder excepted) is assigned to one sheet by the
placement rules of 6.1, whether reviewed or not. Prepare creates a sheet
for every group with at least one active employee, so a department with no
validated evaluation still gets a sheet for the Director's department
decisions. There is one line per sheet × job, counting the sheet's
assigned employees:

- current headcount;
- next year's planned headcount (`his.hr.headcount.plan`, year + 1);
- planned departures in the next 12 months. These are:
  - departures not cancelled with an effective date in that window;
  - employees whose review carries a non-renewal line: proposed or approved
    while the department is before `done`, approved only once it is `done`;
  - employees who reach the retirement age (setting, default 60) in that
    window, from the birthday.

  Each source is also counted on its own;
- employees with a skill gap;
- the number of reviews in each category (five columns, one per seeded
  category; an extra "other" column for categories added later);
- open job requests for the job.

Read by HR Manager, Talent and the Director (the birthday-based count gives
no names). It has a list view grouped by department and a pivot.

### 6.6 Department decisions (`his.hr.gpec.decision`)

The Director writes them in the `decision` step: kind recruitment / training
/ mobility / coaching / reorganisation / other, a description, plus:

- recruitment: a job (required) and a headcount;
- training: a theme (required) and a headcount.

### 6.7 Routing at "Decide"

Per approved action:

| Kind | Creates | Owner / receiver |
|---|---|---|
| training | `his.hr.development.action` (origin "GPEC"), which creates the training need | HR Training holder |
| coaching, mentoring, other | development action (origin "GPEC") | the employee's manager (`parent_id.user_id`), else the Talent holder |
| mobility | development action (origin "GPEC") | Talent holder |
| financial incentive, recognition | task "Apply the incentive decided for <employee>" | HR Manager holder |
| contract non-renewal | stored on the review; shown on the contract review | (contract review flow) |

- Due date of the development actions: 3 months after the decision, the
  same rule as the evaluation.
- Each action line keeps a link to what it created.

Per department decision:

- **recruitment**: sets the `his.hr.headcount.plan` line of the job for
  year = campaign year + 1. The line is a total target: a request is in the
  plan when `planned >= holders + still open + requested`
  (`his_hr_job_request._compute_in_plan`). So the line becomes
  `max(existing planned, current holders) + N`, and is created at
  `current holders + N` when it does not exist. Planned departures are not
  subtracted: a replacement is its own request reason. The department
  manager (or the Talent holder for a director-run sheet) gets a task "File
  the job request for <job> (N, planned by the Director) when the yearly
  window opens". Its deadline is the company's window start when that date
  is in the future, otherwise 30 days from the decision. A request the
  manager files in year + 1 is then in the plan.
- **training**: one `his.hr.training.need` (department, headcount, theme,
  source "GPEC"), which joins the training plan circuit.
- **mobility, coaching, reorganisation, other**: a task to the Talent holder
  with the description.

### 6.8 Links from other processes

- **Contract review:** the HR Manager sees the GPEC decision "do not renew",
  with its year, next to the evaluation's renewal recommendation. It is a
  computed sudo field with `groups=`, as the evaluation link is.
- **Mobility request:** Talent and the Director see the employee's latest
  GPEC category.
- **Employee form:** HR (Talent, HR Manager, Director) gets a "GPEC" smart
  button with the employee's reviews (category history, Δ8). The employee
  never sees it.
- **My Space "To do":** `HR_KINDS` gets the job sheet, the department sheet
  and the campaign, labelled "GPEC" and "Job sheet".

## 7. Access

| Who | Campaign, sheets, table lines, department decisions | Reviews and action lines | Job sheets |
|---|---|---|---|
| Employee | nothing | nothing (never their own) | read `current`; nothing else |
| Department manager | read their department's sheet (kind `department`) from `calibration` on, with its department decisions after `done`; no table lines | read the reviews of that sheet from `calibration` on (their own is never on it, 6.1). Hidden fields: Talent's opinion, the test fields, the evaluation's confidential recommendations, the open development actions. Action lines: only the kinds training, coaching, mentoring, mobility and other, with the Director's decision once `done`; never incentive or non-renewal lines | propose for their team's jobs; read their proposals and the history of those jobs |
| Talent | campaign; every sheet and table line except director-run ones; write in `prepare`, `calibration` | reviews of sheets they can read; write in `prepare`, `calibration` | all; write, validate, refuse |
| HR Manager | as Talent; validate, return | as Talent | as Talent |
| Director | all; every step of director-run sheets; decide all | all except their own (they have none, 6.1); write on director-run sheets in every step; decide the action lines | read |
| HR Payroll, Training, Admin, others | nothing | nothing | read `current` |

How these rules are built:

- Record rules on the sheet, the review, the action lines and the table
  lines. The lines carry the same domain as their parent, plus the kind
  filter for managers.
- Every HR rule carries "not my own" (`employee_id.user_id != user`) as a
  second guard. Placement (6.1) already keeps HR staff's reviews on
  director-run sheets, which HR rules exclude (`sheet_id.director_run =
  False`).
- Fields hidden from managers carry `groups=` (Talent, Director). Computed
  fields read in sudo are never `related`.
- The department sheet does not show the reviews as a one2many: a button
  opens them through a search, so record rules hide the reader's own review
  (the Odoo 19 trap: rules do not filter one2many reads).
- Writes are checked in `create()` / `write()` / `unlink()` of every model, by
  actor, state and field. States move by buttons only, in sudo.
- The policy test forbids ACLs for `base.group_user`, so ACLs use the HR
  role groups. Employees and managers use the self-service group
  `his_hr_leave.group_hr_employee`.

## 8. Settings (company, "to validate")

- Retirement age for the planned-departures count: 60.
- The skill-gap threshold reuses `his_hr.mobility_match_threshold`.

## 9. Screens

All in the `o_his_ui` style, with English source and French and Arabic
translations. They are checked rendered at 1440×900 and 390×844.

- HR Files > Talents > GPEC: Campaigns, Departments, Reviews, GPEC Table,
  and Configuration (categories, grid) for the HR Manager.
- HR Files > Talents > Job Sheets (Talent), plus "Job sheets" for managers
  and employees, next to "My team's evaluations".
- Department sheet form:
  - header with the state and buttons;
  - calibration date and minutes;
  - a button to the reviews;
  - the GPEC table lines of the department;
  - the department decisions (editable in `decision`).
- Review form:
  - header with the employee, job, performance, potential and category
    badge;
  - tabs: Skills (gaps), Level Test, Actions (with the Director's column),
    Evaluation (the confidential recommendations, HR only), History.
- No PDF (my call): the Director works on screen, and the pivot exports to
  a spreadsheet.

## 10. Tests (module tests)

- Job sheets: first version, proposal → validate / refuse, superseded
  history, reading by employee, manager and other, and write guards.
- Campaign preparation and re-preparation (who is in, who is out),
  the placement rules (manager → parent or Management, HR staff → HR team,
  no department), the lines prefilled from the confidential part, and the
  launch tasks.
- The grid proposal and the comment required on an override.
- The skill-gap score.
- The level test: answer creation, and the score once done.
- Each department transition with its required fields; validation by the
  Director when the HR Manager is in the department; return to calibration.
- The Director's decisions and the full routing table of 6.7, including the
  headcount plan line (created and incremented) and the training need.
- The non-renewal guard and the contract review link.
- The GPEC table counts (headcount, plan, departures by each source, gaps,
  categories).
- The access matrix of section 7, read and written by each role, including
  the manager outside their department, the reader's own review, and the
  one2many of action lines.

Then a full CI replay, a rendered check of the screens, and a rolled-back
staging smoke per role.

## 11. Calls made without the user (to review)

1. A dedicated module that also holds the job sheets (section 4).
2. The 4 × 3 grid and the five seeded categories (6.2). HR edits them.
3. Potential is Talent's judgement, in three levels; there is no separate
   potential questionnaire.
4. Only employees with a validated evaluation are in the campaign; the
   Director holder is left out.
5. The department manager reads their department's reviews from
   calibration on (they are in the meeting); they never see the
   evaluation's confidential part through the review.
6. Validation per department, in batch (Δ6). The Director validates a
   department holding the HR Manager's own review.
7. The Director decides every proposed action, and there is no step after
   theirs. "Decide" routes everything at once.
8. Incentives only give the HR Manager a task; pay is unchanged by this
   module.
9. A recruitment decision plans the headcount for next year and asks the
   manager for a job request; it never opens a job.
10. No GPEC data on the internal CV. Akram wanted "everything in the CV", but
    the CV is read by all staff. The development actions (which the employee
    reads) carry the visible outcome.
11. The test result stays on the review; skill levels are updated by hand.
12. A stored GPEC table rebuilt on demand and at the decision step, not a
    live view.
13. Retirement age 60 for the count, as a setting.
14. No escalation job: tasks carry the campaign deadlines.
15. Job sheets: Talent validates managers' proposals (W2-06 step 7). Current
    sheets are readable by every employee.
16. No PDF.

Calls added after the design review (Fable, 2026-12-20):

17. An online level test shows the employee their own score (Odoo's survey
    finish page does this for any scored survey). Survey officers,
    including HR Training, can read the answers, as for every HR survey
    today. Hiding them would need a survey override; it is not worth it for
    a test result that is not a category.
18. Open development actions are shown on the review, and a duplicate
    proposal is not blocked.
19. Placement: department managers join the parent sheet (or
    "Management"), and HR staff join "HR team"; the Director runs both.
    This one rule closes reading one's own review, sheet minutes and
    one-holder table lines, for managers and HR alike.
20. The manager sees performance, potential, category and the development
    kinds of actions in their department. They never see Talent's opinion,
    tests, incentives or non-renewals. After `done` they also see the
    Director's decision on those lines and the department decisions
    (Akram: "the manager is told the final decision").
21. Skill gap = a required skill missing or below level (the training
    definition); a job without required skills is "unknown", not a gap.
22. Recruitment decision = the plan line for year + 1 becomes
    `max(planned, holders) + N`.
23. Prepare turns the evaluation's confidential incentive and "do not
    renew" recommendations into proposed lines, so the Director decides
    them.

## 12. Left to the builder

- Field, view and menu names.
- How "a manager's jobs" is computed (the rule in section 5 is the intent).
- The colours of the categories.
- The task wording.
- Whether the GPEC table is rebuilt in SQL or in Python (Python is fine at
  HIS's size, about 120 employees).
