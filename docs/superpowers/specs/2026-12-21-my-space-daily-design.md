# My Space as the daily home page

Date: 2026-12-21. Owner: Digital Transformation Director. Builder: Claude (lead engineer).

## 1. Intent

My Space (`his_hr_space`, menu "My Space", path `/odoo/my-space`) is the page every staff member is meant to open
**every day** (Director, 2026-12-21). Today it is a once-a-month page: a hero, annual leave, to-do, my requests and
four procedure tiles, capped at 1,200 px and left-aligned, so a 1,840 px screen shows a 640 px empty band and the
lower half is mostly empty. The Director asked to "cover that space" with content an ERP home page normally carries
(research of 2026-12-21: Workday, SAP SuccessFactors, Personio, ServiceNow, Oracle all lead with a greeting and quick
actions, then tasks and requests, announcements, the team (who is out, celebrations), important dates, and documents).

Success: a staff member sees at a glance what concerns them today (to do, who of their team is out, what is coming,
what HR announced) and starts any frequent procedure in one click; a manager additionally sees their team and what
waits for their decision; nothing on the page shows a colleague's private data.

## 2. The page

Full width (centred, up to 1,600 px; the grid uses all of it), three columns from 1,200 px, two on a laptop, one on a
phone. Cards in reading order:

```
┌ Hero: Good morning, Amina · Monday 21 December ─────────────────────────────────────┐
│ job · department · manager chips             [Request Leave] [Exit Permit] [Work    │
│                                              Attestation] [My Documents] [More ▾]   │
└──────────────────────────────────────────────────────────────────────────────────────┘
┌ Today ─────────────┐ ┌ To do (3) ────────────────────────────┐ (span 2)
│ Working day 8-16   │ │ rows (today's list, unchanged logic)  │
│ or "On leave until"│ └───────────────────────────────────────┘
│ or "Public holiday"│
└────────────────────┘
┌ My balances ───────┐ ┌ Who's out in my team ┐ ┌ Coming up (30 days) ─┐
│ Annual 12 d (+bar) │ │ today / this week    │ │ holidays, my leave,  │
│ Recovery 6 h       │ │ name · back on …     │ │ my trainings, my     │
│ pending chip       │ │                      │ │ evaluation deadlines │
└────────────────────┘ └──────────────────────┘ └──────────────────────┘
┌ HR announcements ──────────────────────┐ ┌ My documents ────────┐   (span 2 + 1)
│ last 3 posts of the HR channel, open → │ │ last 3 + request     │
└────────────────────────────────────────┘ └──────────────────────┘
┌ My requests (span 2, unchanged) ───────┐ ┌ Welcome / celebrations┐
└────────────────────────────────────────┘ └──────────────────────┘
┌ My team (managers only, span 3): reports · out today · waiting for me: leave N, overtime N, … ┐
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

Card by card (each card hides itself when it has nothing to say, except To do and My requests which show their
existing empty states):

- **Hero**: greeting by time of day in the user's timezone and language, the date, the existing chips; quick actions
  as buttons in the hero (Request Leave, My Documents, All My Leave, Propose a Training, Request a Mobility; other
  modules add theirs, e.g. Exit Permit and Work Attestation from `his_hr_documents`). The "My procedures" card goes:
  its tiles move into the hero.
- **Today**: from the employee's working schedule and leaves: "Working day, 08:00-16:00", "On leave until Thursday",
  "Public holiday: <name>", "Weekend". Read in sudo from the employee's own calendar and leaves only.
- **My balances**: annual leave (existing figure and bar), recovery hours (`his_hr_time` recovery allocations) when
  any, pending requests chip.
- **Who's out in my team**: colleagues of the same department plus the manager and direct reports, absent today and
  in the next 7 days; shows name, avatar and the return date only (never the leave type or reason). Source:
  `hr.leave.report.calendar` read in sudo, restricted to that set of employees and to validated leaves.
- **Coming up (next 30 days)**: public holidays of the company calendar, the user's approved leave, training sessions
  they are registered to, their evaluation steps with a deadline, their mission orders. One dated list, sorted.
- **HR announcements**: the last 3 messages of the company's HR announcement channel (existing
  `res.company.his_hr_announcement_channel_id`, already used for newcomer posts): author, date, first 200 characters
  as plain text, "Open the channel". HR posts there from Discuss: no new model. Hidden when no channel is set.
- **My documents**: the 3 latest employee-visible documents of the user's file, link to all, and the "Request a Work
  Attestation" action when `his_hr_documents` is installed.
- **Welcome**: colleagues of the company whose first contract started in the last 30 days (sudo search on the
  first `hr.version` start date; `newly_hired` is a 90-day create-date flag and would list everyone after the prod
  import). Name and department only. **No birthdays** (the only public flag is set by HR, not by the employee: not
  consent) and no work anniversaries.
- **My team** (users with direct reports): number of reports, who of them is out today, and what waits for the
  user's decision: the user's To do activities counted per kind (`res_model` of the already loaded activities), each
  count opening the To do filtered on that kind. Same source as To do, so a count always matches what opens.

Recovery, overtime and training data live **in `his_hr_space` itself** (it already depends on `his_hr_qvp`,
`his_hr_pay`, hence on time and training). Only modules that depend on `his_hr_space` (`his_hr_evaluation` now,
`his_hr_documents` later) add items, through hooks: `_his_upcoming(employee, start, end)` returns dated items,
`_his_quick_actions()` returns hero buttons, `_his_waiting_kinds()` extends the manager counts.

## 3. Rules and constraints

- No new read access to `hr.employee`, `hr.leave` of others or any private field for plain employees. Every
  cross-employee value is computed in sudo inside a fixed, minimal domain and returned as display text (name, return
  date). Tests check that a plain employee never receives a leave type, reason, birth date or another employee's
  balance.
- The page is a TransientModel recomputed on each visit: every card is one bounded query (no per-row loops over the
  company); a test caps the query count for a 50-employee department.
- Fields read by `his_mascot` helpers and pinned by `his_mascot/tests/test_upgrade_guard.py`
  (`action_server_his_space`, `action_his_todo`, `his_hr_kind`, annual_available ... mobility_ids) keep their names.
- The width change applies to My Space only (HR Results shares `.o_his_space`: give My Space its own class).
- Bottom padding leaves room for the mascot buttons (bottom right).
- Arabic: logical properties only; the `→` in the leave rows becomes a mirrored arrow.
- English source + fr.po + ar.po; sharp corners; navy/teal palette (existing `o_his_ui` tokens).

## 4. Approaches considered

- **A. Extend today's form-based page (chosen).** Same TransientModel, more computed fields and x2many cards, the
  shared `o_his_ui` styles. Fits the existing tests, the mascot helpers and the module dependency direction; no JS.
- B. An OWL client action dashboard. More freedom (live refresh, drag and drop), but a rewrite of a page that works,
  new JS to maintain, and the mascot helpers and upgrade guard would need rewriting.
- C. Odoo's Spreadsheet/Knowledge dashboards: Enterprise only.

## 5. Delivery

One PR on `his_hr_space` (+ small inherits in `his_hr_time`, `his_hr_training`, `his_hr_evaluation`), tests,
review, merge, staging smoke as a plain employee, a manager and an HR officer, screenshots at 1,840 / 1,366 / 390 px
in en, fr and ar. The `his_hr_documents` quick actions and the mission items arrive with that module's PRs.

## 6. Left to the builder

Icons, exact copy, the greeting thresholds (before 12:00 / 18:00), the order of quick actions beyond the first two,
the "More" overflow on phones.

## 7. Calls after the design review (Fable 5.2, 2026-12-21)

1. Dependency direction fixed as written in section 2 (time, training in `his_hr_space`; hooks for the others).
2. **Rendering**: cards about the user's own records stay x2many/kanban, searched **without sudo**. Cards about other
   people (Who's out, Welcome, Coming up's public holidays, Announcements, My team's "out today") are **computed Html
   fields** built server-side from escaped values (`markupsafe`), avatars through
   `/web/image/hr.employee.public/<id>/avatar_128`. Nothing from another employee is ever an x2many record the client
   re-reads. The privacy test calls `web_read` with the form's field spec as a plain employee.
3. Today: the day's schedule comes from `his.hr.shift.change._his_calendar_for(employee, day)` (shift swaps), work
   intervals for that day in the user's timezone, the holiday name from global `resource.calendar.leaves`, the user's
   own validated leave (full, half day or hours). No calendar or a flexible one = the card is hidden.
4. Who's out: validated leaves only, active employees only, at most 8 names then "+N more"; name, avatar and return
   date only. (Core already lets any internal user read `hr.leave.report.calendar` company-wide over RPC; this page
   shows less. Restricting the core model is a separate question for HR.)
5. Announcements: read **without sudo** (the card shows only what the user can already read in Discuss), comments
   only (`message_type='comment'`), authors in an HR group, plain text (`html2plaintext`), 3 latest. The company
   setting is relabelled "HR Announcements Channel". Hidden when unset or unreadable.
6. Coming up, evaluation items: searched with the user's rights (self-assessment deadline to the employee, the
   evaluator's deadline to the evaluator): no hidden stage is revealed.
7. One compute per card (`_compute_today`, `_compute_balances`, `_compute_out`, ...) so the mascot's
   `create({})` + `annual_available` read does not pay for every card; a test caps the queries of a full page load.
8. Layout: `grid-auto-flow: dense` so hidden cards leave no holes; screenshot the poorest profile (no calendar, no
   documents, no team) too. `_transient_max_hours` raised to 168 so a tab left open over a weekend still works.
9. Exit permits and missions are not counted in this PR (their module does not exist yet); `his_hr_documents` adds
   them through `_his_waiting_kinds()` / `_his_upcoming()`.
10. **Not in this PR, question to the Director**: making My Space the page every staff member lands on after login
    (a home action for employees who have none, never overwriting a chosen one; teachers keep `/my/teaching`). It
    reverses the "land on the app grid" decision of `his_web_ui`, so it waits for the Director's yes.
