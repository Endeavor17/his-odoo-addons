# HR redesign, step 1: "My Space" and "To Do"

Date: 2026-12-06. Status: decided by Mohamed (direction A "Registre" + B's "to do" entry,
delivery order 1: the "to do" entries first). Calls marked *(my call)* are mine.

## Why

The UX audit of 2026-12-03 (`~/HR Processes/audit-ux-rh-2026-12-03.html`) rated two findings
"Bloquant" before any styling issue:

- **Employee**: no "my HR space". Leave, anomalies, training, mobility and documents sit in
  three apps; "My Attendance Anomalies" lives under Time Off, where nobody looks.
- **Manager**: no "to do" list. Leave approvals live in Time Off, Rate My Team and Team
  Training under HR Files (hidden behind "+"), mobility opinions on a request form, training
  confirmations on event registrations. The systray activity menu groups by technical model
  name ("Event Registration", "Hiring").

The bug lots (#101-#106) made these screens *reachable*; they are still *scattered*. Step 1
gives each person one place that opens on what they have to do.

## The whole redesign (for context)

1. **This step**: "My Space" (employee) and "To Do" (everyone with HR tasks, mainly managers).
2. Registre on the 3 key screens (leave request, leave approval, HR employee file) + HR Files
   menus regrouped into 6 entries (Employees, Recruitment, Time, Payroll, Training, Talents).
3. The other 56 audit findings screen by screen, then PDFs and emails.
C (calendar, timeline) comes after, as it needs JS.

## Goals

- An employee opens one app tile and sees: annual leave balance, what they must do (anomaly
  to justify, QVP questionnaire to answer), their requests in progress, and the few actions
  they start (request leave, propose a training, request a mobility, open their documents).
- A manager sees every HR task assigned to them in one list, labelled by what it is (Time
  off, Mobility opinion, Training, Rate my team, Attendance), soonest deadline first, and one
  click opens the screen where the task is done.
- Desktop 1440x900 and phone 390x844 both usable. English source, French and Arabic.

## Non-goals

- No approve/refuse directly from the list (one extra click accepted in the audit; the
  approval screen gets Registre in step 2).
- No change to the existing HR Files / Time Off menus (step 2), no new landing action on
  login, no change to who gets which task.
- No change to his_theme. The app icon is provisional until Abdo's HIS icon set (brand point
  already with Mohamed).

## Anti-goals

- A dashboard of counters and charts. This is a work list, not a report.
- Anything that shows a person data about someone else they cannot already read.
- Cards, gradients, emoji, marketing copy (audit rules).

## Approaches considered

1. **New glue module `his_hr_space`**, depending on `his_hr_qvp` and `his_hr_pay` (so it sees
   every HR module): a transient "My Space" record computed for the logged-in user, and a "To
   Do" action on `mail.activity`. *Chosen*: every manager task already creates a
   `mail.activity` for that manager (core leave approval, anomalies, training confirmation,
   mobility opinion, Rate My Team), so "To Do" needs no new task model; the ten HR modules are
   untouched.
2. Spread "My Space" over the ten modules by inheritance (each adds its section). Cleaner
   dependency-wise, ten times the files, nothing gained for a page that must see everything.
3. An OWL client action or a portal page (`/my/hr`). Best layout control, but JS (out of the
   "views, QWeb, SCSS + a little Python" rule) or a second UI outside the backend.

The employee cannot read `hr.employee` (core gives it to HR officers only), so "My Space" is
not the employee form: it is a `TransientModel` record created per visit.

## Design

### Module `his_hr_space`

- `depends`: `his_hr_qvp`, `his_hr_pay`. Added to the CI module list.
- Security: model access on `his.hr.space` for `his_hr_leave.group_hr_employee` (read,
  write, create). Global record rule: own records only (`create_uid = user`).
- `his.hr.space` (TransientModel, `_transient_max_hours = 24` *(my call)*: a page left open
  through the day must not crash on its next click).

### App and menus

- New app tile **My Space** (fr "Mon espace", ar "مساحتي"), sequence before every other app,
  groups `his_hr_leave.group_hr_employee`. Icon: provisional flat icon in brand navy.
- Menu **My Space**: server action `his.hr.space.action_his_open()` creates the record for
  the user and returns its form (target `current`, no breadcrumb noise).
- Menu **To Do** (fr "À traiter", ar "مهامي"): window action on `mail.activity`.

### "To Do": `mail.activity` extension

- `his_hr_kind` (Char, computed, not stored): a label from a fixed map `res_model -> label`
  in one place (`HR_KINDS`): Time off, Allocation, Attendance, Overtime, Training, Training
  session, Mobility, Rate my team, Retention, Turnover, Development plan, HR document,
  Deadline, Departure, Contract review, CNAS reduction, Hiring, Recruitment, Position, Job
  request, Employee file, Payroll. Unknown model: the model's description.
- `his_is_hr` (Boolean, computed, searchable): `res_model in HR_KINDS`.
- `action_his_open()`: the record's `get_formview_action()` (it honours the light forms
  that `get_formview_id` already returns, e.g. training registrations for managers without
  Event rights), except **Rate my team** (activity on `his.hr.qvp.campaign`, which a manager
  cannot read): opens `his_hr_qvp.action_his_qvp_rating`. If the user cannot read the record,
  fall back to core `action_open_document`.
- Action **To Do**: domain `[('user_id', '=', uid), ('his_is_hr', '=', True)]`, order
  `date_deadline`, one kanban view (works the same on desktop and phone) whose card click
  calls `action_his_open` (kanban `action`/`type` attributes). Card = one Registre row:
  kind (label style) and deadline on the first line (overdue in red, "today" in bold), then
  the summary, else the record name. Empty state: "Nothing to do. New tasks (leave to
  approve, anomaly to justify...) appear here."

### "My Space" form

Read-only form, no chatter, title = "My Space", sections in this order:

1. **Identity line**: name · job · department · manager (from `hr.employee.public`).
2. **Annual leave**: "N days available" (the annual leave type's `virtual_remaining_leaves`
   for the user's employee) and "k requests pending" (own `hr.leave` in `confirm`/`validate1`),
   and the page's only primary button **Request leave** (opens a new `hr.leave` form with the
   annual type preset).
3. **To do (n)**: the same activities as "To Do" (kanban subview, same card, same click), plus
   one row "Quality of work life questionnaire, <month>" with an **Answer** button when the
   user has an `invited` answer in an `open` campaign (the URL is built server side in sudo at
   click time; no token stored on the record). Empty: "Nothing to do."
4. **My requests**: own leave requests that are pending or approved and not over, own
   training needs not closed, own mobility requests not finished; each a short kanban list
   (state badge, dates), card click opens the record (`get_formview_action`), hidden when empty.
5. **Shortcuts** (secondary buttons): Propose a training, Request a mobility, My documents
   (payslips and certificates), All my leave.

A user without an employee record sees a single line: "Your account is not linked to an
employee file. Contact HR."

### Style (Registre)

Small SCSS file in the module, backend bundle, scoped to `.o_his_space`: section titles in
the label style (`--his-font-label`), thin rules (`--his-line`) between rows, radius
`--his-radius`, no shadow, the one primary button; on phone the sections stack and buttons go
full width. Only `--his-*` tokens, no new colour.

### Language

English source, `i18n/fr.po` and `i18n/ar.po` complete (CI checks missing terms).

## Tests

- My Space as an employee: balance and pending count, own requests only (another employee's
  leave never appears), tasks = own HR activities only (a non-HR activity and another user's
  activity excluded), QVP row present only with an invited answer in an open campaign, and
  "Answer" returns that user's survey URL.
- `action_his_open`: leave approval as manager opens the leave; training registration opens
  the light form; Rate my team opens the rating action, not the campaign.
- Access: an employee cannot read another user's `his.hr.space` record.
- Render check (not a unit test): employee and manager, desktop and phone, French and Arabic.

## Delivery

Branch `feature/hr-space`, one PR to main, local CI replay, merge on green, then staging
`odoo-upgrade his_hr_space --install` and a render smoke as Walid (employee) and Karim
(manager). One fresh reviewer at the end of the plan.

## Left to the builder

Exact card markup, the icon drawing, the order of shortcuts, wording of empty states within
the meaning above.
