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
- **Welcome / celebrations**: colleagues of the company hired in the last 30 days (`hr.employee.public.newly_hired`),
  and birthdays this week **only for employees who opted in** (`birthday_public_display`); hidden when empty. No
  work anniversaries (start dates are HR-only data).
- **My team** (users with direct reports): number of reports, who is out today, and what waits for the user's
  decision, counted per kind (leave, overtime requests, overtime weeks, mobility opinions, exit permits, missions),
  each count opening the matching list. Counts come from the same domains as the To do and the approval menus.

Evaluations, trainings and missions are contributed by the modules that own them (they depend on `his_hr_space`, not
the other way round): each inherits `his.hr.space` and the view, adding its items to Coming up / My team.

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
