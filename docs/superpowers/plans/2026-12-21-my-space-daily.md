# My Space as the daily home page: plan

Spec: `docs/superpowers/specs/2026-12-21-my-space-daily-design.md` (section 7 overrides earlier text).
Branch `feature/my-space-daily`. Test-first: each task writes its failing test, sees it fail, then builds.

Bench: `BASE=sod_ci_gpec ~/sod-fix/t.sh ms <worktree> his_hr_space,his_hr_evaluation,his_mascot,his_access_base
/his_hr_space,/his_hr_evaluation,/his_mascot,/his_access_base`.

## Rulings the spec leaves open

- `_his_quick_actions()` is the view: other modules add hero buttons by inheriting the form (an `xpath` into
  `div.o_his_space_actions`), the Odoo way for buttons in a form arch. No Python hook.
- `_his_waiting_kinds()` is the `HR_KINDS` registry modules already extend (`his_hr_evaluation` does): the manager
  counts group the user's To do activities by `res_model`, so a new kind is counted as soon as it is in To do.
- The manager counts open the To do filtered on their kind: one small transient line per kind
  (`his.hr.space.waiting`), written when the page opens (`action_his_open`), never by `create({})` (the mascot).
- Who's out shows "until <last day>" (the last day of leave) instead of a computed return date: the same
  information without guessing the next working day.
- Coming up shows at most 8 items; Who's out at most 8 names, then "+N more".
- Announcements: authors are users of `hr.group_hr_user` or OdooBot (newcomer posts are made by the system).
- No "More" dropdown on phones: the hero buttons wrap.

## Task 1: one compute per card, page width and sharper layout (no behaviour change)

Files: `his_hr_space/models/his_hr_space.py`, `views/his_hr_space_views.xml`, `static/src/his_space.scss`.
- Split `_compute_space` into `_compute_hero`, `_compute_todo`, `_compute_balances`, `_compute_requests`. Pinned field
  names stay in `his_hr_space.py`. `_transient_max_hours = 168`.
- Form class `o_his_myspace` (HR Results keeps `o_his_space`): up to 1,600 px, centred, three columns from 1,200 px,
  two below, one below 768 px, `grid-auto-flow: dense`, bottom padding for the mascot.
- Hero: greeting by time of day and the date (`greeting`), quick actions (Request Leave, My Documents, All My Leave,
  Propose a Training, Request a Mobility); the My procedures card goes.
- Tests (`tests/test_space.py`): greeting follows the user's timezone; `create({})` + `annual_available` costs
  fewer queries than a full read (separate computes).

## Task 2: Today

- Fields `today_title`, `today_detail`, `today_icon`. Calendar from `his.hr.shift.change._his_calendar_for`, else
  the version's / employee's calendar; none or flexible: hidden. Window from `his.hr.time.anomaly._his_window`.
  Global `resource.calendar.leaves` give the holiday name; own validated `hr.leave` (searched without sudo) gives
  "On leave until ..." (whole day) or the remaining hours (part of the day).
- Tests (`tests/test_cards.py`): working day hours; public holiday; own full-day leave; half-day leave; weekend;
  flexible calendar hidden.

## Task 3: My balances

- `recovery_hours`: sum of `his_remaining_hours` of the user's own validated Recovery Time Off credits still open
  (searched without sudo). Card shows annual + recovery + pending chip.
- Tests: recovery hours shown; zero hidden.

## Task 4: Who's out, Welcome, My team (Html built from escaped values)

- `out_html`: same department + manager + direct reports, active, validated leaves (`hr.leave.report.calendar`,
  sudo) today and next 7 days; name, avatar URL (`hr.employee.public`), "until <date>"; 8 names then "+N more".
- `welcome_html`: company employees whose first contract start (`hr.version.contract_date_start`, min per employee)
  is in the last 30 days; name and department.
- `is_manager`, `report_count`, `team_out_html` (reports out today), `waiting_ids` (transient lines per kind, filled
  in `action_his_open`, each opens the To do on its kind).
- Tests: names and return dates appear, leave type and reason do not; inactive / refused / other department
  excluded; 8-name cap; escaping (`<script>` name); welcome window; manager card counts match To do and the open
  action filters on the kind; plain employee gets `is_manager` False.

## Task 5: Coming up, announcements, documents

- `upcoming_html` from `_his_upcoming(employee, start, end)` (list of `(date, icon, text)`): public holidays, own
  approved leave, own training registrations (sudo, own `his_employee_id` only: the field is HR-only), sorted, 8 max.
  `his_hr_evaluation` adds the self-assessment deadline (employee) and the evaluator's deadline, searched with the
  user's rights.
- `announcement_html`: last 3 `comment` messages of `company.his_hr_announcement_channel_id`, read without sudo,
  authors in HR or OdooBot, plain text (`html_to_inner_content`: `html2plaintext` adds `*bold*` marks) cut at 200 characters, link to the channel; hidden when unset or
  unreadable. Company field relabelled "HR Announcements Channel" (`his_hr_dossier`, no migration).
- `document_ids`: 3 latest employee-visible documents of the user's file (without sudo), link to all.
- Tests: holiday / leave / training items in order; evaluation items for employee and evaluator only in the right
  states; announcement shows HR comments only, plain text, hidden for a channel the user cannot read; documents
  only visible types.

## Task 6: privacy and cost

- `test_privacy.py`: as a plain employee, `web_read` with the form's field spec (from `get_views`) returns no
  colleague leave type, reason, birth date or balance.
- Query cap: full page `web_read` for a 50-employee department under a fixed count.

## Task 7: i18n, versions, render, handoff

- fr.po + ar.po for every new term (export, then merge with references). `his_hr_space` 19.0.1.1.0,
  `his_hr_evaluation` 19.0.1.0.1, `his_hr_dossier` unchanged version (label only: needs a `-u`, which the
  deploy does for changed modules).
- Lint, full module tests, screenshots at 1840 / 1366 / 390 px (employee, manager, poorest profile, Arabic).
- HANDOFF "Last updated" entry.
