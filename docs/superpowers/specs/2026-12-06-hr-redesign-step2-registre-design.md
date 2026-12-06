# HR redesign, step 2: Registre on the three key screens, HR Files in six entries

Date: 2026-12-06. Status: decided by Mohamed (direction A "Registre", delivery order 1, "go
ahead" = decide and build). Calls marked *(my call)* are mine. Step 1 (My Space, To Do) is
merged (PR #107).

## Why

The 2026-12-03 audit (`~/HR Processes/audit-ux-rh-2026-12-03.html`) rated these findings on
the three screens every role meets:

- **Leave request (employee)**: a 3-line computed title ("Walid Simple on Annual Leave: 1
  days (06/12/2026)"), "( 1 jours )", no balance on the form, a status bar that reads "To
  Approve > Refused > Approved", the refusal reason only in the chatter (English, raw UTC),
  "Cancel" ambiguous on a refused request, no button that says "send" on the full-page form.
- **Leave approval (manager)**: diagonal "TO APPROVE" ribbons, "Amount" under the duration,
  "7,00 / 10,00", sick leave listed with no button (HR decides) so the manager thinks
  something is stuck, an English banner "A supporting document is required…".
- **HR employee file**: 7 tabs with the HR "HR File" tab last, three grey header buttons of
  equal weight, the contract version bar looks like a status bar, group titles in capitals.
- **Menus**: about 22 top-level entries in HR Files across 9 modules, overflowing under "+";
  duplicated labels (Training / Training Needs / Team Training; Mobility / Mobility
  Requests); "My Attendance Anomalies" under Time Off where nobody looks.

## Goals

- Each of the three screens reads like a well-made official form (DSFR): the context first
  (balance, who decides), label/value lines with thin rules, sentence-case headings, one
  filled blue button.
- The employee knows, before sending, what happens next and what balance remains.
- The manager sees at a glance what needs a decision and what is only for information.
- HR Files shows six work entries (Employees, Recruitment, Time, Payroll, Training, Talents)
  plus Configuration, each role reaching exactly what it reached before.
- English source, French and Arabic; desktop 1440x900 and phone 390x844.

## Non-goals

- The Time Off dashboard (12-month calendar, "Pending requests: 0" counting allocations):
  core JS, step 3 or C.
- Approve from My Space / To Do, a "who else is away" strip (C, needs JS).
- The OdooBot "Congratulations!" note on new employees (core Python on create), the Mon–Sun
  work-location grid (core fields): step 3.
- A "current contract" summary on the employee file *(my call)*: contract fields live on
  `hr.version` behind `hr.group_hr_manager`; a summary readable by HR officers would need
  new related fields and an access review. Step 3.
- No change to his_theme, to who approves, to access rights.

## Design

### Shared: the Registre stylesheet (`his_hr_base`)

`his_hr_base/static/src/registre.scss` (backend bundle, next to `rtl_text.scss`), scoped to
a form class `o_his_registre` added by each screen:

- group titles (`.o_horizontal_separator`): sentence case, normal letter spacing, a 1px
  `--his-line` rule;
- `.o_his_reg_context`: the context block at the top of a sheet (big number in
  `--his-navy-700`, muted lines in `--his-ink-60`);
- `.o_his_reg_next`: "what happens next" note, a 3px navy rule on the inline-start side, no
  background, no radius;
- the kanban row classes of the approval list (below).

Only root tokens of his_theme (`--his-navy-700`, `--his-ink-60`, `--his-line`). **Fix in
passing**: step 1's `his_space.scss` reads `--his-text-muted` and `--his-navy`, which his_theme
defines only inside `.his-pos`; in the backend they resolve to nothing. Switch to the root
tokens.

### Leave form (`his_hr_leave`, inherits `hr_holidays.hr_leave_view_form`)

Every leave form inherits that view (manager, dashboard and dialog variants are primary
children), so one inheritance reaches them all.

- Form class `o_his_registre`; the computed title stays hidden in every variant (the
  breadcrumb already names the request).
- The two status bars are hidden; a state badge sits in the context block *(my call)*: a
  request has one current state, not a path.
- **Context block** (top of the sheet):
  - for a type with allocation: "N days available" (`virtual_remaining_leaves`, no
    trailing zeros) and "Balance after this request: M days" (`his_balance_after`);
  - "Refused: <reason>" when refused (`his_refuse_reason`, see below);
  - the state badge (saved records only).
- **Duration line**: the inline "( 1 jours )" is hidden; a "Duration" label shows
  `his_duration_label` ("1 day", "2 days", "Half a day", "3 hours"), translated singular
  and plural.
- **Next step** (`his_next_step`, shown while pending or new):
  - approver is the current user: "You decide on this request."
  - validation `no_validation`: "This leave is recorded without approval."
  - validation `both`, first step: "<manager> approves, then HR validates. Without an answer
    within <h> hours, a reminder is sent. You are notified of the decision."
  - otherwise: "<approvers> decide(s) on this request. Without an answer within <h> hours,
    a reminder is sent. You are notified of the decision."
  `<h>` = `his_hr.leave_approval_hours` (default 48, the reminder cron's own setting). The
  approvers come from core `_get_responsible_for_approval()` (our override adds the HR
  admin), read with sudo for names only (an employee cannot read his manager's record).
- The core English banner "A supporting document is required…" is hidden and replaced by
  ours: "Attach the supporting document required for this type of leave." (translated).
- Header: a filled **"Send Request"** button (`special="save"`) on a new record only
  (saving a leave = sending it, Odoo 19 creates it in "To Approve"). The dashboard dialog
  hides the header and keeps its own footer. The core "Cancel" button reads **"Withdraw
  Request"**.
- Python (small, `hr.leave`): `his_balance_after`, `his_duration_label`, `his_next_step`
  (non-stored computes); `his_refuse_reason` (Char, stored, readonly) written by
  `action_refuse` when the refusal wizard gives a reason (the chatter message stays).

### Approval list (`his_hr_leave`, inherits `hr_holidays.hr_leave_view_kanban`)

The card body is replaced by a Registre row *(my call: replace rather than patch eight
nested divs)*:

- line 1: employee name (bold) — state badge only when not pending;
- line 2: leave type · dates (`request_date_from` → `request_date_to`) · duration label;
- line 3 (allocation types): "Balance after: M of N days" (no decimals when whole);
- line 4 muted: "Sent on <date>";
- actions: Approve / Validate (filled), Refuse… (secondary) as today; when the request is
  pending and the user can do none of them: "For information · HR decides".
- Ribbons removed; the kanban `js_class` and header stay.

### Employee file (`his_hr_dossier` + `his_hr_lifecycle`, inherit `hr.view_employee_form`)

- Form class `o_his_registre` (sentence-case group titles, thin rules).
- Subtitle under the name (HR officers): matricule · job title · department · manager.
- Tabs: Work → **Job**, Personal → **Identity**, HR File → **File Documents** moved third
  (after Identity). Order: Job, Identity, File Documents, Payroll, Resume, then the rest.
- The version timeline in the header gets a label "Contract version" so it no longer reads
  as a status bar.
- "CNAS Reduction" leaves the header for the gear menu (server action bound to the form,
  group HR admin). The header keeps "Launch Plan" and "Register Departure".

### HR Files menus in six entries

Rule *(my call)*: the six entries and the sections under them carry **no groups**; every
leaf carries the groups that limit it. A folder without visible leaves disappears (core
`_visible_menu_ids` only shows folders through a visible action menu), so each role keeps
exactly its leaves, and a self-service leaf is no longer hidden by a staff-only parent.

New folders in `his_hr_dossier` (the only module below every leaf they hold):
`menu_hr_files_employees` (10), `menu_hr_files_time` (30), `menu_hr_files_talents` (60).
Existing folders stay the entry when one module owns all their leaves: Recruitment (20) and
Payroll (40) keep their groups (every leaf is for those groups), Training (50) loses its
groups. Configuration (100) unchanged. *(my call)* CNAS Reductions and Induction Cohorts stay
with the employee lifecycle (hiring incentive, onboarding), not under Payroll and Training:
moving them would mean moving those folders down to his_hr_dossier for one leaf each.

| Entry | Leaves (groups unchanged unless noted) |
|---|---|
| Employees | Employees list (`hr.open_view_employee_list_my`, HR officer) *(new)*, Hirings, Induction Cohorts, Follow-ups, Deadlines, Contract Reviews, Departures, CNAS Reductions, Medical Visits (HR admin), Documents, My Documents, Acknowledgements |
| Recruitment | unchanged (Job Requests, Yearly Needs, Staff Jobs, Applications, Interview Slots, Configuration) |
| Time | My Attendance Anomalies (moved out of Time Off), section Attendance (unchanged), Legal Leave Register (HR admin) |
| Payroll | unchanged (Monthly Pay Sheets, Pay Items) |
| Training | folder without groups: Needs (now also manager + employee; replaces "Training Needs"), Team Training, Plans / Sessions / Room Calendar / Development Plan (training, head, director) |
| Talents | section Mobility (groups dropped: Requests now also manager + employee, replaces "Mobility Requests"; Internal Suggestions talent), section Quality of Work Life (unchanged), Rate My Team |

Removed: `menu_his_hr_leave` (its two leaves moved), `menu_his_training_my_needs`,
`menu_his_my_mobility` (same actions as Needs and Requests).

## Testing

- `his_hr_leave`: next-step text per validation type and for the approver himself; balance
  after on a new and a saved request; duration label singular/plural/half day; refusal
  reason stored by the wizard; the form arch carries the Send button and no status bar.
- Menus (`his_hr_space`, the module that sees all ten): for employee, manager, talent,
  training, director, HR admin, attendance, payroll: every leaf visible before is reachable
  through visible ancestors, HR Files has at most seven direct visible children, the
  employee reaches exactly his self-service leaves. Existing tests on removed menus updated.
- Local CI replay of all HR modules, then render (desktop + phone) of the three screens as
  Walid (fr and ar), Karim and Meriem, and the menus of each role.

## Rollout

One PR to main, self-merge on green CI, staging `odoo-upgrade -u` of the changed modules
(his_hr_base, his_hr_dossier, his_hr_leave, his_hr_lifecycle, his_hr_time, his_hr_pay,
his_hr_training, his_hr_mobility, his_hr_qvp, his_hr_space), render smoke. Prod: not without
Mohamed.
