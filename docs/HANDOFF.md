# Handoff: HIS Odoo ERP

Read this first in a new session. It is the single entry point: architecture,
modules, deployment, current state and known gaps. **Keep it current**: update
the "State" and "Open items" sections in the same PR as the work that changes
them.

- Last updated: **2026-12-26 (2)**: **a teacher chooses their own password at the first login** (PR #209, `his_hr_academic`
  19.0.1.14.0, design `docs/superpowers/specs/2026-12-26-teacher-first-password.md`). After login, `/my/password` comes before
  anything else, with a "Later" link that asks again at the next login. `res.users.his_password_temporary` says the password came
  from HIS: set whenever staff or a script set somebody else's password, so a reset by HIS asks again. A space copied with the
  password no longer refuses the login. **In production since 2026-12-26 (`v2026.12.26.1`).** The contact of the teacher space is
  filled in there.
- 2026-12-26: **teacher space, part 1** (branch `feature/teacher-space-part1`, `his_hr_academic`
  19.0.1.13.2, `his_website` 19.0.1.3.0, spec and plan `docs/superpowers/*/2026-12-25-teacher-space-part1*`). `/my/teaching`
  shows where the teacher stands (answer, decision, offer, contract, signature) from the real records, and boxes only when
  they contain something. Renewal form: the rest opens after a "yes", only the modules of the chosen department, choices 2
  and 3 on demand, home university filled in when known, nothing typed is lost after an error. Contact box on every page of
  the space (Settings > General Settings > Teacher Space Contact, empty by default). A queued mail confirms each new or changed
  answer. A teacher always lands in the space after a login, and skips the login page when already logged in. **In production since
  2026-12-26 (`v2026.12.26`)**, checked there with a fictional teacher, then removed. Set there: sender of the new template, home
  universities of the batch.
- 2026-12-25: **production is online** (since 2026-12-24; server facts in `his-infra`), and the first
  teacher batch is ready: 15 Law teachers answer the renewal survey for Spring 2027; the mails wait for the Director's word.
  Facts for whoever continues: "Open Renewal Survey" only takes teachers with a signed contract **in Odoo**, and production
  has none, so the batch is opened by a script kept outside this public repo; a link `/ar/web/login?login=<address>` opens the
  login in Arabic with the username filled in. Merged and in production: #201 (teachers have no two-factor nor passkeys, hidden
  and refused; the login forgives capitals and spaces), #202 (Faculty Affairs fill in a renewal for a teacher), #203 (Campus+
  questions after a "yes").
- 2026-12-24 (3): **catalogue complete at 1,564 articles**. 70 missing articles added through
  `tools/seed/sources/ajouts.csv` (the place for any new article), three duplicate pairs merged, 66 photos, stock levels for
  coffee, tea and ice cream. Loaded on staging. The load no longer overwrites a price or a cost typed in Odoo. Rule: cleaning
  and kitchen, one article per type whatever the brand; sold at the till, one article per product.
- 2026-12-24 (2): **stores and storekeeper's own requests** (branch
  `feature/stores-and-direct-requests`; `his_stock_mdm` 19.0.1.11.0, `his_purchase` 19.0.2.5.0, `his_role_catalogue`
  19.0.1.4.0). Eight stores under WH/Stock and an Internal Use operation (a manager validates it). The Storekeeper role
  approves their own request on submission when every item belongs to a category marked "Approved by the Storekeeper" (Copy,
  Café, Restaurant, cleaning), with a supplier and prices; no amount limit (Director). The purchasing officer is told and
  makes the order; Finance confirms it as before. Requests stay reserved to managers.
- 2026-12-24: **buyer told when a supplier bill is paid** (branch `feature/payment-notice`,
  `his_purchase_finance` 19.0.1.5.0): a note on the purchase order, e-mailed to the buyer and the Purchasing Officer. First
  of the four requests of the inventory manager (2026-12-24); the others are in the entry above.
- 2026-12-23 (night, 2): **article codes by family** (branch `feature/article-codes`,
  `his_stock_mdm` 19.0.1.10.0, README there). A new article gets `BEV-0001` from its category instead of `INV-NNNNNN`;
  nobody types or changes a code, an article without a family is refused to users. "Café / Divers" is sorted into real
  families (new: Coffee & Tea `HOT`, Ice Cream `ICE`, each with a Cafeteria tab). Codes of the catalogue are in
  `tools/seed/codes_articles.csv`; run `tools/codes_articles.py` after the converter. Left out of the load
  (`tools/seed/hors_catalogue.csv`): 33 headings of the old till and "Tabnija Miel", to identify.
- 2026-12-23 (night): **one modern look for every survey** (branch `feature/survey-look`,
  `his_hr_lifecycle` 19.0.1.2.3, spec `docs/superpowers/specs/2026-12-23-survey-look-design.md`). Split page: a navy
  panel (logo, shapes of the mark, title, progress) and one large question on an open white page; a slim bar and grid
  questions as tiles on a phone. Still nothing to declare for a new survey. The end page of an opinion survey no longer
  says "You scored 40%" or "you have failed the test": that text needs a question with a correct answer, or a
  certification. Known and not fixed there: the shipped surveys list one language only (Arabic on staging). A survey
  sent to a person opens in their language, but the shared QR link of a training evaluation and the GPEC review do not.
- 2026-12-23 (evening, 2): business role **Events Manager** (`his_role_catalogue` 19.0.1.3.0, branch
  `feature/events-manager-role`): Events administrator, no HR right. To put on a job position.
- 2026-12-23 (evening): **Events without an HR role, employee created again** (branch
  `fix/employee-reuses-identity`). `his_hr_training` 19.0.1.0.2: the Training, Participants and Training File tabs of
  the core event form are for HR Training, HR Manager and Executive Director; an Events administrator with no HR role
  could not open any event (a hidden field is still read). `his_hr_base` 19.0.1.3.1: a deleted employee keeps their
  identity; creating them again takes it back with its number (staff identity held by no employee, archived included).
- 2026-12-23 (later): **first job sheet of a position + "Open Positions"** (branch
  `fix/first-job-sheet`). `his_hr_gpec` 19.0.1.0.1: a new sheet starts as "Current" and current sheets are locked, so
  Talent could not write the first one on screen. `his_hr_recruitment` 19.0.1.0.1: the menu "Staff Jobs" is now "Open
  Positions" / « Postes à pourvoir » (positions that went through a job request). **Renaming a menu or an action: an
  upgrade keeps the old translations**, a pre-migration must clear them (see `migrations/19.0.1.0.1`).
- 2026-12-23: **the HR Files tile stays in HR Files** (branch `fix/hr-files-tile`, `his_hr_dossier`
  19.0.1.3.2). A tile loads a web address, and the web client finds the app from the action in it: "All Employees" used
  the Employees app's own action, so HR staff landed there. It now has its own action (`/odoo/hr-files-employees`).
  **Never point the first entry of an app at an action that another app uses.**
- 2026-12-22 (night): **where access is decided, made visible** (branch `feature/access-screens`,
  `his_access_base` 19.0.2.2.0). Settings > Users & Companies > **Job Positions**, beside Business Roles (Odoo files
  the same screen under Employees > Configuration > Recruitment); business roles have their own **Access** tab on the
  position; the user page opens with the current position, its business roles and those of a running stand-in. Screens
  only: nobody's rights change.
- 2026-12-22 (later): **academic HR, the HR team's requests** (branch `feature/acad-hr-requests`,
  `his_hr_academic` 19.0.1.10.0, spec `docs/superpowers/specs/2026-12-22-acad-hr-requests-design.md`). A priced offer
  is validated by someone else before it is sent (states To Validate / Validated, new role "Faculty Affairs (Offer
  Validation)", never together with "Faculty Affairs"); new role "PFE Manager" for projects, dissertations and juries,
  Quality keeps internship reports and remarks; flat fees name their domain, specialty or module and are paid once per
  year or semester, "Domain Head" added (HR types the amount, not known yet); the Moustachir agreement is one scan per
  teacher, signed by hand, uploaded on the contract and required by "Attach the Pieces" (the company file is gone);
  "Signed by Hand On" is required before a contract goes to the director and is cleared by a reprint; "Send a
  Reminder" on offers, missing documents, contracts to sign and renewal surveys. **After the upgrade, give the two new
  roles**: no offer can be sent and no PFE or jury mission confirmed until someone holds them. This replaces the
  2026-12-16 decision that one officer goes from the offer to the pay file alone, for the offer only.
- 2026-12-22: **My Space shows its own menu at login** (branch `fix/my-space-menu`, `his_hr_space`
  19.0.1.2.1): landing on My Space left the top bar empty, or on the app opened before in the same browser tab, even
  by another account. A server action used as a home page must return its own `id`, or the web client cannot find
  its menu.
- 2026-12-21 (night): **HR administrative documents, PR 3** (branch `feature/hr-admin-forms`,
  plan `docs/superpowers/plans/2026-12-21-hr-admin-documents-pr3.md`, `his_hr_documents` 19.0.1.2.0). HR's other
  forms as py3o templates on the company letterhead (pages 1, 2, 4, 7-10 of `DOCUMENTS_RH_HIS.pdf` + the Arabic
  standard contract): D1 leave request / D2 recovery request ("Print the Form" on the time off, employee, manager,
  HR Admin), D7 / D8 exit authorisations = the leave certificate of annual / unpaid / exceptional leave (numbered
  at validation, emailed and filed as before), D4 work certificate at the effective date (numbered, handed over on
  paper: no signing link, copy filed "Work Certificate" restricted), D9 departure clearance (numbered at
  registration, "Print the Clearance", HR Admin), D10 overtime request ("Print the Form"), D11 contract sent by
  `action_send_contract` (Executive Director from the company). `his.hr.acknowledgement._his_request` prints with
  the report's engine and takes `send_link=False`; the QWeb drafts keep their xmlids; the leave certificate leaves
  the Print menu. Staging: `-u his_hr_documents,his_hr_dossier,his_hr_leave,his_hr_lifecycle` (migration wires the
  leave types). HR to check: D11 body names HIS (HTC/IRA adapt it), company RC / NIF / Arabic name for the contract
  header. Generator outside the repo: `~/sod-fix/ad-work/pr3/make_forms.py`.
- 2026-12-21 (evening): **HR administrative documents, PR 2** (branch
  `feature/hr-admin-processes`, plan `docs/superpowers/plans/2026-12-21-hr-admin-documents-pr2.md`,
  `his_hr_documents` 19.0.1.1.0). Three processes with HR's own forms as py3o templates (wording and layout of pages
  3, 5, 6 of `DOCUMENTS_RH_HIS.pdf`, company letterhead and «العامل»/«الموظف» per company): **exit / absence
  permit** = leave type in hours decided by the manager, D3 filed at validation (no number), HR records one after
  the exit with a reason; **mission order** `his.hr.mission` (manager or HR files, Executive Director decides, HR
  Manager for the Director's own), numbered D6 + validated "Business Mission" time off (hidden, Odoo-only),
  overlap blocks, cancel and early return handled; **work attestation** `his.hr.work.attestation` (employee asks
  in HR Files > My Work Attestations, HR generates D5, missing data listed, vacataires refused).
  `hr.leave.type.his_doc_report_id` picks the form printed at validation (PR 3 wires D7/D8). Not done: My Space
  button (other PR), staging install (`-u his_hr_documents`), HR's answers (permit paid? D6 "العنوان الإداري" =
  company Arabic address for now). Template generator outside the repo: `~/sod-fix/ad-work/pr2/make_forms.py`.
- 2026-12-21 (later): **HR administrative documents, PR 1** (branch `feature/hr-admin-documents`,
- **2026-12-21 (later)**: **My Space as the daily home page** (branch `feature/my-space-daily`, spec
  `docs/superpowers/specs/2026-12-21-my-space-daily-design.md`, section 7 = calls after Fable's review; plan
  `docs/superpowers/plans/2026-12-21-my-space-daily.md`). `his_hr_space` 19.0.1.1.0: full width (up to 1,600 px), a
  greeting and the frequent procedures in the hero, then Today (schedule, leave, holiday), To do, My balances (annual +
  recovery hours), Who's out in my team, Coming up (30 days), HR announcements (the company's renamed "HR
  Announcements Channel"), My documents, My requests, Welcome and, for managers, My team (out today, what waits per
  kind, each opening the To do on that kind). Cards about other people are server-built escaped text (name, public
  avatar, return date; never a leave type or reason), tested through `web_read`; `his_hr_evaluation` adds its
  deadlines to Coming up. Not in this PR: My Space as everyone's landing page (waits for the Director). Prod not done.
- **2026-12-21** (later): **HR administrative documents, PR 1** (branch `feature/hr-admin-documents`,
  spec `docs/superpowers/specs/2026-12-21-hr-admin-documents-design.md`, plan `...-pr1.md`). New module
  `his_hr_documents` (company document code HIS/HTC/IRA, legal name, employer number, letterheads, yearly no-gap
  register `N° 0001/RH/<CODE>/<YEAR>`, HR Files > Configuration > Document Templates); `his_report_templates` swaps
  the page-background letterhead (`lh_first`/`lh_next`) for the record's company at print; academic HR-03..07 and
  the pay table are flagged (HIS unchanged, HTC/IRA print on their own). `his_name_ar`/`his_address_ar` moved to
  `his_hr_base`. Staging needs `odoo-upgrade his_hr_documents --install`; set the HTC/IRA codes by hand (README).
- 2026-12-21: **Remarks from the Director's walk-through** (branch `fix/remarques-2026-12-21`).
  Account page `/my/home`: no invoice tile any more (`his_website`, one rule on `portal.portal_docs_entry`: no tile
  pointing to `/my/invoices`, whichever module adds it). Portal accounts (teachers) no longer see "Log out from all
  devices" nor "Delete account" on `/my/security`, and the server refuses both (`res.users` in `his_website`); staff
  keep the first. Public site: the phone page no longer scrolls sideways (a `g-5` row), smaller hero, buttons and
  header, footer compacted to one band (644 -> 379 px on a phone, 346 -> 190 px on a laptop). App grid
  (`his_web_ui`): Escape does nothing on the grid, at landing or over an app (follow-up the same day: the grid is a
  page, you leave it by choosing an app or with Back; Escape in its search box still clears the text); the grid opened
  over an app sets the URL to `/odoo` (refresh stays on the grid, Back returns to the app and its URL). The mascot is renamed **Oblivious** (migration 19.0.2.2.0 renames it in every stored text and language).
  State brought up to date: GPEC (#176, smoke 18/18), the teacher form v2 (#177, smoke 16/16), the renewal sheet
  write-back (#178, #179; W7 inactive, the staging semester's tab cleared) and the teacher landing on `/my/teaching`
  (#180) are merged and on staging. Prod not done.
- 2026-12-20: **GPEC, `his_hr_gpec`** (spec `docs/superpowers/specs/2026-12-20-hr-gpec-design.md`,
  section 11 = calls made while the user was away, design reviewed by Fable; plan
  `docs/superpowers/plans/2026-12-20-hr-gpec.md`). Versioned job sheets (missions, KPIs, scope, autonomy, career
  prospects; managers propose, Talent validates). Yearly GPEC campaign after the annual evaluation: one review per
  employee with a validated evaluation (performance, potential, category from a performance x potential grid, skill
  gaps, optional level test, Talent's opinion, proposed actions incl. the evaluation's confidential incentive and
  "do not renew"), one sheet per department: preparation, calibration meeting with the department manager, batch
  validation (HR Manager), Director's decisions. Department managers are reviewed on the parent department's sheet
  (or "Management"), HR staff on "HR team"; both are run by the Director and HR cannot read them. A stored GPEC
  table per sheet and job (headcount, next year's plan, planned departures incl. retirement age 60, skill gaps,
  categories). Decisions go to development actions (training ones become training needs), department training
  needs, next year's headcount plan (target = max(planned, holders) + N) and the contract review (non-renewal).
  Nothing goes on the internal CV. Prod not done. **Open for HR**: the five categories and the grid, retirement age,
  potential scale. **Next**: the mobility changes and the grouped reminder to the Director (both wait for HR's
  policy answers).
- 2026-12-19: **Annual evaluation, `his_hr_evaluation`** (merged PR #175, **installed on staging 2026-12-20**, smoke
  13/13; spec
  `docs/superpowers/specs/2026-12-19-hr-annual-evaluation-design.md`, section 10 = calls made while the user was
  away; plan `docs/superpowers/plans/2026-12-19-hr-annual-evaluation.md`). Built from Akram's notes on the Wave 2
  drawings (`~/HR Processes/Wave 2/Akram/`): yearly campaign (HR prepares the list, cancels who should not be
  evaluated, launches), self-assessment, manager's evaluation (criteria, objectives, recommendations, confidential
  part on incentive and contract renewal), HR opinion (Talent, HR-only review), validation (HR Manager, the Director
  for the HR Manager's own), kept recommendations become development actions, employee signs in Odoo or on paper,
  neutral CV line. Mobility requests and contract reviews show the latest evaluation. **Next: GPEC (W2-08)**, which
  reads the confidential part; then the mobility changes (managers consulted one after the other, amendment or new
  contract, People Review window if HR confirms) and one grouped reminder to the Director on job requests. Prod not
  done. Open for HR: criteria list, the 4-level scale, 3-month seniority and 10-day signature settings.
- 2026-12-19 (evening): **Overtime follow-ups** (`his_hr_time` 19.0.1.4.0, branch
  `fix/hr-overtime-minors`), the review minors that should not reach production: the person who made a request
  withdraws it while it waits (state Withdrawn, out of the caps); Agree/Decline only shown to who can answer;
  the native Approve/Refuse overtime buttons of the Attendance app hidden (only the weekly validation approves);
  the deviation explanation frozen once decided; emergencies to regularise by the next working day of the company
  schedule (a Friday gives Monday; public holidays not counted); notice, escalation lead and recurring-alert
  settings can be 0; a recovery day refused when the schedule of that day would count other hours than planned
  (changed shift); a credit locked while a day is set or paid (two decisions at once: the second is replayed);
  "Postpone" only to a later date; paying before the deadline ends the credit that day. **Left as they are**
  (cosmetic or one-off, from the review ledger): the employee's notice is posted in the approver's language with an
  ISO date; a regularise to-do of another HR Manager may stay; requests waiting on staging escalated on the first
  run; no bounds on the start time typed in; orphan parameter `his_hr.overtime_hr_threshold_hours` in the
  database; the manager's deviation to-do stays after escalation and there is no reminder at the 48 h expiry; weeks
  validated before 19.0.1.3.0 have no recovery credit (staging test data); a partly planned credit gets no day-7
  reminder and the plan wizard clears all its to-dos; the director's message omits date and hours; no pivot of
  recovery balances and no credit form with the buttons (to-dos open the native allocation form).
  The HR Files tile sent HR staff to the Employees app (fixed 2026-12-23, see the top); it still opens on its
  first visible entry. Proposed to the user on 2026-12-19: open it on the HR to-do list.
- 2026-12-19: **Overtime for all of HIS (TO-BE 02a/02b/02c) + turnstile relay** (spec
  `docs/superpowers/specs/2026-12-19-hr-overtime-design.md`, section 10 = decisions taken while the user was away;
  plan `docs/superpowers/plans/2026-12-19-hr-overtime.md`). Four PRs: #170 `tools/zk_relay` (runs ON the
  ZKBioSecurity server, reads its database read-only, pushes to `his.hr.punch.his_import_rows` over JSON-2;
  this installation has no API client type; **not installed: needs admin access to that server**, query to verify
  there, see its README; no real badge data on staging without the user's OK); #171 `his_hr_time` 19.0.1.1.0
  request (reason list, caps 24 h notice / 12 h a day / 8 h a week, the HR Manager decides every request, the
  director for the HR Manager's and the attendance officer's own, emergencies regularised next morning, employee
  consent to recover, recurring-reason alert); #172 overtime weeks (deviation to the manager 48 h, weekly HR
  validation is the only way lines get approved, recovered hours out of pay, art. 36 rest days paid and credited);
  #173 recovery credits (`Recovery Time Off`, plan 15 d / take 30 d, the director's derogation: postpone,
  impose a day or pay; RECOT/RECRD pay items). Every open value is a setting "to validate". **Open, the user's**:
  policy §2.3 reason list (placeholders seeded), legal points (refused emergency keeps its hours, rejected
  deviations, art. 36 double counterpart, 24 h/month cap), DRH decision lead time, direction/RH out of the circuit,
  ZK personnel IDs for every tracked employee. The maintenance/hygiene clock is untouched (never a pay source).
  **On staging 2026-12-19**: #171 (`fb35f28`, rolled-back smoke 15/15), #172 (`fc92ab7`, smoke 10/10) and #173
  (`d84acfa`, smoke 14/14), auto `-u`, 0 errors; smoke scripts in
  `.superpowers/sdd/2026-12-19-hr-overtime/staging/` (git-ignored, overtime worktree). Prod not done.
- 2026-12-19: **`his_mascot` model list** (19.0.2.1.0, spec
  `docs/superpowers/specs/2026-12-19-his-mascot-model-list-design.md`, plan
  `docs/superpowers/plans/2026-12-19-his-mascot-model-list.md`). The user turned the model on on staging (key, pilot
  group) and got only the fallback: NVIDIA's free MiniMax M3.1 Flash gave no reply at all in 25-30 s while Qwen 4
  answered the same key in under a second. The single "Model" setting becomes a short ordered list (Settings >
  Mascot > Models; default Qwen 4, then MiniMax; the stored model moves first on upgrade). A failing model is
  skipped 15 minutes and the question tries the next one (two at most, about 12 s worst typical wait); a 429, a
  refused key or an unreachable provider skips every model 1 minute; an hourly task skips models the provider no
  longer lists; each row shows its status. Staging's Model setting was switched to Qwen 4 by hand on 2026-12-19
  before this change.
- 2026-12-18 (night): **`his_mascot` V3** (19.0.2.0.0, spec
  `docs/superpowers/specs/2026-12-18-his-mascot-v3-design.md`, plan `docs/superpowers/plans/2026-12-18-his-mascot-v3.md`).
  Zellij helps with the ERP: an OpenAI-compatible model (plain `requests`, `tools/llm.py`, no new package) only
  picks one of five read-only helpers (`find_menu`, `my_leave`, `my_todo`, `my_requests`, `open_my_space`); Odoo
  runs it as the user and shows a card that never goes back to the model. Small talk is labelled "Chat, not from
  the ERP" and refused on any digit, link or listed word. **The model is OFF by default and needs a pilot group**
  (Settings > Mascot > Language model); no key anywhere in the repo or on staging. Counters hold no text
  (per user and hour; per helper and day with nobody named), purged after 90 days. A migration rewrites
  `answer_who` and the My Space tour stop unless an admin edited them. Open, the user's decisions: which questions
  staff really ask (default: the five helpers), the pilot group, whether typed text may go to NVIDIA (abroad, law
  18-07) or to a self-hosted endpoint, Darija routing quality (spec section 12). Live check on localhost
  2026-12-18 with the user's NVIDIA key (typed by the user, removed after): `minimaxai/minimax-m3.1-flash` answered 9 of
  10 within 1.4-2.5 s and routed all 9 right (fr, ar, Arabizi); the miss was a free-tier 429. `moonshotai/kimi-k3.1-pro`
  answered none within 8 s (timeouts, "Overloaded" 503, a 30 s empty reply). The free tier returns 429 after a few
  calls in a row: the 20-per-hour limit does not protect against it. **Default model: `minimaxai/minimax-m3.1-flash`**
  (the user's choice after the check); the switch and the pilot group stay empty, so nothing turns on by itself.
  **On staging 2026-12-18** (PR #167, `13d026f`): the deploy's automatic `-u` ran the migration (0 ERROR in the
  log); `answer_who` rewritten in en/fr/ar; model OFF, no key, no pilot group; rolled-back shell smoke 17/17 (V1
  answers with the model off, the five helpers return cards for a sample employee). Prod not done.
- 2026-12-18: new module **`his_mascot`** (V1, spec `docs/superpowers/specs/2026-12-18-his-mascot-design.md`,
  plan `docs/superpowers/plans/2026-12-18-his-mascot.md`). Zellij, a zellij ink ring in the bottom corner: a greeting
  and a five-stop spotlight tour on first login (driver.js, vendored, fetched only when a tour starts), the PDF guide
  in a modal (uploaded in Settings > Mascot), and a chat that answers by rule only (joke for a bad word, scripted
  answers, fallback). No LLM, no business data, no message logged or stored. Odoo's chat bubbles are lifted above
  her while she is shown; she is raised above the app grid, hidden in Discuss. Backend bundle only (not in the POS,
  website, portal). Flags on `res.users.settings`. **On staging 2026-12-18** (PR #164, `f0f4356`, `odoo-upgrade his_mascot --install`, 52 s cut, backup and log in
  `/root/backups/odoo-upgrade-2026-12-18-190120.log`; rolled-back smoke OK in fr and ar). Prod not done. Open: the
  Darija word list needs a native check, the Arabic copy needs proofreading, no guide PDF is shipped (upload one in
  Settings > Mascot to show the Guide button). V2 (optional LLM) waits for the user's go.
- 2026-12-17 (evening): the points PR #161 set aside are fixed (spec
  `docs/superpowers/specs/2026-12-17-teacher-module-changes-followups-design.md`, migration 19.0.1.6.0).
  "Prepare a New Offer" copies the teaching in force (change lines in, dropped and replaced lines out) and shows
  once. A change offer is refused once the contract it changes is cancelled. A contract cannot be cancelled
  while a change offer waits for the teacher. A replacing line of the same module keeps the exception rate (Faculty
  Affairs still check it). The contract form sums the hours and amounts that count. The drop mail goes to the
  application's address first, and the history says so when the teacher has none. A reprint queues the contract
  kind of FLP rows that joined. The contract button reads "Ask for the Documents". Contracts before printing lose
  their pointer to a PDF of the old order (files kept). When the teacher's answer cannot be recorded, the offer
  page says so and nothing changes.
- 2026-12-17: a teacher's modules change until the contract goes to the director (spec
  `docs/superpowers/specs/2026-12-17-teacher-module-changes-design.md`; HR print and sign contracts around the end of
  the semester). **Contract steps, new order:** checked -> Send (asks the teacher's documents, no contract attached) ->
  documents -> complete -> **Generate** (print for signing) -> Convene -> signing batch -> signed; copies / notified /
  handed over are optional. **Change Modules** on an accepted offer (programme head or Faculty Affairs) opens a change
  offer (source "Change"): added modules, or a line marked **Replaces** with its new semester total; the teacher accepts
  it like any offer; its lines join the open contract (no HR-06 before signing) and a printed contract is reprinted
  by itself. **Drop** on a line (reason + hours taught, pre-filled from the Registrar, absences deducted): the line
  stays, printed and paid on its hours taught (0 = not printed, not paid, not attested), the teacher gets a mail, the
  teaching need reopens. **Group** changes the student group (not printed: no reprint). A signing batch cannot go to
  the director while one of its teachers has an unanswered change offer. FLP teachers: no buttons, the FLP sheet now
  updates their contract until signing. A change after signing stays manual. Migration 19.0.1.5.0 (a generated, unsent
  contract goes back to checked; the "pieces" mail is recreated). Before deploying on a server, list the contract reports with a template uploaded by Faculty Affairs (`py3o_template_id` on HR-04/05/06): such a template still loops over every line, dropped ones included, until it is updated to `objects.print_line_ids`. Earlier, on 2026-12-14: PR #133 (real templates)
  merged and on staging (`5ef159c`, smoke 11/11); PR #143 (HR-03 offer) on staging (smoke 14/14).
- 2026-12-16: access-control hardening, one PR per area (#144 to #151): supplier payments and
  orders, supplier invoices, tills, meal credits, HR, teacher pay, role engine, stock / admissions / content /
  maintenance. The rule of each area is in its PR and its tests. What changes in daily work: only Finance records
  supplier invoices; nobody decides for themselves (own leave, clock-ins, shift, meal wallet, teacher fee or pay gap);
  statuses move with their buttons. **A server needs, before this version:** one active "Executive Director (HR)", at
  least two Faculty Affairs accounts, and the tills closed.
- 2026-12-16 (evening): seven more role pairs that one account may not hold (`his_access_base/models/separation.py`,
  `docs/rbac.md` section 4). Only a *new* combination is refused: an older account stays until it is corrected. A
  stand-in for Finance by a buyer or the Director stays allowed. New module **`his_control`**: the read-only role
  "Internal Controller" and its menu "Control" (see its README). **To install by hand** on a server
  (`odoo-upgrade --install his_control`), then to give to a job position: nobody holds it yet.
- 2026-12-15 (evening): one HIS look for every public page (spec
  `docs/superpowers/specs/2026-12-15-pages-and-hr03-offer-design.md`, PR 1 of 2). `his_website` gives every
  website and portal page the title band, light ground and white cards (`his_website.page_band`; a portal page
  names itself with `his_page_title`); the teacher space starts with "To do". **Every** survey page has the HIS
  look through `#wrapwrap.o_survey_background` (`his_survey.scss`, `views/survey_templates.xml`): the `his_branded` switch is gone, nothing to declare for a
  new survey. Jobs without address read "Bordj El Kiffan, Algiers" instead of "Remote". PR #142, merged.
- 2026-12-15 (evening), PR 2: **HR-03 is a priced offer** (`his.acad.sheet`). Programme head completes -> "Price to
  Check" -> Faculty Affairs check and send -> "Waiting for the Answer" -> "Accepted" / "Declined". The teacher
  answers at `/his/acad/offer/<token>` (no account) or Faculty Affairs record it; **only an acceptance opens the
  contract**, at the accepted rate, then frozen. A rate off the grid is a normal exception and needs a reason (Faculty
  Affairs, 2026-12-15). Programme heads no longer send nor print HR-03: it shows the pay; nor do they read the
  Hourly Rates grid any more (user, 2026-12-15). Document = Faculty
  Affairs' Arabic Word file, numbered `S27ODT-n` (one sequence per semester, starts at 1). Sheets sent before
  count as accepted (migration 19.0.1.3.0). Generator: `make_hr03_odt.py` in the academic workspace.
- 2026-12-15 (morning): document templates are edited **in the browser**: Collabora CODE
  (free edition) + our own WOPI connector in `his_report_templates` (PR #140, spec
  `docs/superpowers/specs/2026-12-15-template-editor-design.md`). Edit saves a draft that nothing prints;
  Apply runs the upload checks and a test PDF, then goes live; the previous template is one click away;
  History says who changed what. Staging only: production waits for the user to see the trial. The editor
  needs the system parameter `his_report_templates.collabora_url` (empty = no Edit button).
  **On staging since 10:07 UTC (`62cb7d3`, his-infra `33b3b6a`), checked in Chrome as a designer**: HR-07
  edited, tested, applied, attestation printed in Arabic, rolled back; programme head and QA get no Edit
  button and are refused. First opening 1.5 MB: 6 s that day (~1 MB/s), 100 s at a simulated 16 KB/s;
  next openings 2 to 4 s. Open: DNS record for the editor (temporary address today, see
  his-infra `staging/README.md`), and the production decision.
- 2026-12-15 (late night): the public site on miniodoo is now the HIS careers and
  teacher space (`his_website`, PR #137, `f3830b3`, installed on staging 01:42 UTC): HIS palette and font,
  navy header, official address/phones/social links (from his.edu.dz), home "Teach at HIS", fr + ar; and
  `his_theme` left the category Theme (the `website` module dropped its assets on every website page).
  Template uploads now list the `py3o` fields/loops the new file lost and refuse unless confirmed
  (PR #138, `72f3a66`, on staging, rolled-back smoke 5/5 on HR-07); in-browser editing, set aside that night, was decided and built
  the next morning (above). Academic HR PDFs refreshed (dated 2026-12-15).
- 2026-12-15 (night): the pay table template now appears in Academic HR >
  Configuration > Document Templates (it was missing from the screen's domain, so Faculty Affairs could
  neither download nor replace it). PR #135 below is merged (`d1a1bd7`) and on staging since 23:52 UTC
  (auto -u, 0 ERROR, rolled-back smoke 5/5).
- 2026-12-15: three academic fixes found while writing the user guide on staging:
  IT badge tasks now link the teacher's public profile (where Badge Ready / Badge Disabled are) and the
  button closes the task whoever holds it; contracts search on a stored teacher name (Faculty Affairs
  have no read on persons); the teacher portal follows the teacher's language, not the website's
  `frontend_lang` cookie (it showed English to French and Arabic teachers).
- 2026-12-14 (evening): fix, Faculty Affairs and programme heads could not open
  Academic HR > Teaching Sheets (access error on `his.person`, seen on staging); the teacher name is now
  read in sudo, as on the contract. Earlier the same day: the real HIS templates (PR #133, `5ef159c`,
  on staging since 19:55 UTC, rolled-back smoke 11/11): attestation HR-07 on request, real HR-04, HIS
  letterhead, real teacher pieces, pay pro rata.
  Before that the same day: teacher application intake (PR #132) and PR 8 (#131), both merged.
- Facts checked against git, `gh` or the files in this repo on 2026-12-09 have no
  tag. Anything taken from older working notes and not re-checked is tagged
  **UNVERIFIED (as of <date>)**. Server state was not checked in this session:
  nobody logged in to a server.
- Owner: Digital Transformation Director (Mohamed). The lead engineer (Claude)
  decides routine choices alone. The Director's explicit OK is needed for anything
  that touches production, real data, access rules or accounting/POS records.

---

## 1. Architecture

- **Odoo 19.0 Community**, official image pinned by digest
  (`odoo:19.0@sha256:dd9013e6…`, in both `Dockerfile` and `.github/workflows/ci.yml`).
  Odoo core is never edited. All custom code lives in this repo as addons.
- **This repo = custom addons + vendored OCA modules.** Vendored code carries a
  `VENDOR.md` (origin, version, commit): `web_responsive`, `helpdesk_mgmt`,
  `helpdesk_mgmt_crm`, `report_py3o` (LibreOffice documents).
- **Deployment image**: `Dockerfile` copies the repo to `/opt/his-addons` (not
  `/mnt/extra-addons`, which is a volume and would mask the new code).
  `deploy/image/install-py3o.sh` adds LibreOffice (writer, no GUI), free fonts
  (Carlito, Caladea, Liberation, Noto, Amiri) and pinned py3o libraries for
  `report_py3o`: about +113 MB compressed, +530 MB on disk.
  `deploy/image/his-entrypoint.sh` wraps the official entrypoint:
  1. it lists the installed modules whose code changed since their last `-u`
     (`modules_modifies.py`);
  2. with `HIS_AUTO_UPGRADE=1` (staging) it upgrades them before serving; without
     it (prod) it only logs a warning;
  3. it warms the registry and asset bundles in the background (`rechauffer.py`).
- **Identity backbone**: `his_person_core` holds one `his.person` per human
  (student, employee, applicant), delegated to `res.partner`, with the lifelong
  institutional matricule. HR, CRM, admission, helpdesk, meals and recruitment
  all link to it through `*_identity_bridge` modules.
- **Access backbone**: `his_access_base` assigns rights from the employee's job
  position (`hr.job` → `his.role` → groups). `his_role_catalogue` ships the
  starting list of business roles. See `docs/rbac.md`.
- **Language rule**: source strings in **English**, plus a complete
  `i18n/fr.po` (and `ar.po` where it exists). One font only, from `his_theme`.
  CI enforces both (`tools/verifier_polices.py` and a test in `his_access_base`).
- **Look**: backend navy `#003874`, teal accent `#00acc0`, Figtree font, sharp
  corners (radius 0 on controls, cards ≤ 4px). The HR modules pilot a shared design
  system (`o_his_ui` classes in `his_hr_base`). Never edit `his_theme` for HR styling.
- **Satellite systems**: Metabase (dashboards opened from Odoo, signed URLs,
  `his_metabase`, `his_pos_dashboard`), n8n (admission webhook relay from
  GoHighLevel and scripts), Google Sheets import (`his_person_sync_sheets`).

## 2. Modules (2026-12-11)

47 modules. Every module except `web_responsive` is installed and tested in CI.
Each module's `README.md` holds its own rules and assumed gaps. The root `README.md`
module table is **stale**: it predates purchases, finance, HR, hygiene and roles.

| Area | Modules |
|---|---|
| Identity | `his_person_core`, `his_hr_base`, `his_academic_base`, `his_person_sync_sheets`, `his_partner_dz` (Algerian RC/NIF/NIS/AI/NIN) |
| Access | `his_access_base`, `his_role_catalogue`, `his_control` (read-only Internal Controller) |
| CRM / admission | `his_crm_pipeline` (replaces GoHighLevel), `his_crm_identity_bridge`, `his_admission` |
| Academic HR (Wave 3) | `his_academic_base` (catalogue: semesters, specialties, groups, modules), `his_hr_academic` (being built, see §5), `his_hr_academic_jobs` (teaching calls on the website `/jobs`; the only academic module that pulls in `website`). Campus+ and InSite were removed on 2026-12-11 (`docs/decisions/2026-12-11-academic-hr-scope.md`) |
| HR (Waves 1–2 + redesign) | `his_hr_dossier`, `his_hr_lifecycle`, `his_hr_recruitment`, `his_hr_leave`, `his_hr_time`, `his_hr_pay`, `his_hr_training`, `his_hr_mobility`, `his_hr_qvp`, `his_hr_space`, `his_hr_evaluation`, `his_hr_gpec` |
| POS (3 tills: Cafeteria, Restaurant, Copy Center) | `his_pos_ui`, `his_pos_copy_center`, `his_pos_menu`, `his_pos_numbering`, `his_pos_partner_scope`, `his_pos_tva` (9 % VAT included), `his_pos_finance`, `his_pos_dashboard` |
| Meals | `his_meal_management` (cards, prepaid plans, credits at the till) |
| Stock / purchasing | `his_stock_mdm` (catalogue governance), `his_purchase`, `his_purchase_finance`, `his_patrimoine` (fixed assets) |
| Facilities / support | `maintenance_university`, `his_hygiene`, `helpdesk_mgmt` + `helpdesk_mgmt_crm` (OCA), `his_helpdesk_identity_bridge` |
| Website | `his_website` (public site = HIS careers and teacher space; needs `website_hr_recruitment`, links to `/my/teaching` from `his_hr_academic`) |
| Platform | `his_theme`, `his_web_ui`, `web_responsive` (OCA), `his_mail_async` (invoice PDF and mail off the request), `his_metabase`, `his_discuss` (Discuss skinned like WhatsApp in HIS colours; `tests/test_upgrade_guard.py` fails when an Odoo update moves what it hooks into: fix the hook, never the test), `his_mascot` (welcome guide Zellij: greeting, tour, PDF guide, rule-based chat; V3: optional model that routes to read-only helpers run as the user; same kind of upgrade guard) |
| Documents | `report_py3o` (OCA engine: ODT templates → PDF through LibreOffice), `his_report_templates` (template screen, trusted Template Designer group, upload checks, company letterhead swap; see its README for the security rules), `his_hr_documents` (HR's own forms: company document identity, letterheads, register numbers) |

Design history: `docs/superpowers/specs/` (what and why) and
`docs/superpowers/plans/` (how), one pair per feature since 2026-08-25.

## 3. Workflow, CI, deployment

**Working agreement**: spec → plan → build (TDD) → one independent review →
merge on green CI → staging smoke per role. No stacked PRs. Feature branches only.
Claude may merge its own PRs once CI is green.

**CI** (`.github/workflows/ci.yml`, runs on every push and PR):
- `lint`: ruff check + `ruff format --check` (ruff 0.16.7, **also formats Python
  blocks inside `.md` files**), pylint-odoo, the single-font check, eslint, and
  gitleaks over the full history.
- `tests`: first runs `deploy/image/install-py3o.sh` (same LibreOffice runtime as
  the image), then installs `l10n_dz` + POS, loads the DZ chart of accounts and the
  category tree, then installs **all** modules with `--test-enable`. It fails on any
  failure or error, **or if fewer than 400 tests ran**.
- `image` (main only, after lint + tests): pushes
  `ghcr.io/endeavor17/his-odoo:sha-<commit>` and `:main`, then calls the
  staging Dokploy webhook. **A merge to main redeploys staging automatically.**
- A **new module must be added to `MODULES` in `ci.yml`**, or it is never tested.
- **Browser tours do not run in CI.** Run them locally in the
  `odoo19-chromium-ws` image and read the `skipped` lines.

**Promotion to prod** (`.github/workflows/promotion.yml`): push a tag
`vYYYY.MM.DD` on a main commit already tested on staging. The tag re-labels the
existing image; nothing is rebuilt. Prod changes only when someone sets
`IMAGE_TAG` on the prod server by hand, then runs a targeted `-u`.

**Local development**: `docker compose up -d` (Odoo on :8069, repo mounted).
Python 3.12, ruff 0.16.7, pylint-odoo and `gh` are installed on the workstation.
A full local CI replay takes about 10–16 min. **UNVERIFIED (as of 2026-10-20)**

## 4. Environments

**Staging**: `miniodoo.his.edu.dz`, database `his_dev`.
UNVERIFIED (as of 2026-12-07).
- It is a dev area: test and break freely there. Its data is worthless.
- Deploys automatically from main through the image (see §3). Upgrades of already
  installed modules happen at container start.
- **New modules are NOT installed automatically.** Run
  `odoo-upgrade <module> --install` on the VPS about 1 minute after the webhook.
  That script takes a backup and logs to `/root/backups/odoo-upgrade-*.log`.
- The compose files live in the private repo `Endeavor17/his-infra` (`staging/`).
  Server change log: `/root/server-setup-log.md`.
- **Hardened on 2026-12-17** (his-infra `staging/README.md`, "Sécurité de l'hôte"):
  Dokploy, Traefik, n8n and Metabase upgraded; the database has separate roles
  (Odoo is no longer a database superuser, Metabase reads through a read-only
  role) on a private Docker network; Odoo runs without kernel capabilities;
  12-character passwords and invitation-only signup. Recreate Traefik with
  `staging/host/traefik-run.sh`, never with Dokploy's "Reload Traefik".
- `workers = 4` and `report.url = http://127.0.0.1:8072` prevent the
  wkhtmltopdf deadlock. HTTP/3 is off in Traefik and must stay off.
- A Claude instance runs on this VPS. It cannot push to GitHub: it leaves
  patches or bundles in `/root/work`, and its commits fail ruff format and `fr.po`.
- Last known code: `bca869a`, with every HR module and the purchase/POS finance
  modules installed.

**Production**: separate server (addresses and access: see `his-infra`; SSH
keys only, Dokploy panel by SSH tunnel only). UNVERIFIED (as of 2026-10-25).
- **The server is hardened but empty.** No Odoo, Metabase or n8n yet, and **no
  backups**. DNS for `odoo.` and `bi.` points here. The planned database is
  `his_prod`.
- It will be seeded "perfect, down to the IDs", after a rehearsal on a throwaway
  database. The review workbooks are ready: HR EMP-001..118 and catalogue
  INV-000001..001166.
- Any action here needs the Director's explicit OK. Prepare the exact commands
  and the rollback path first.

**n8n**: `n8n.his.edu.dz`, plain docker-compose outside Dokploy. Academic workflows: see
`deploy/n8n/README.md` (exports without secrets, credentials by name). Workflows are
inactive on staging. UNVERIFIED (as of 2026-10-14).

Credentials are never kept in this repo. Ask the Director.

## 5. State (2026-12-11)

- **No open PRs.** The last work merged is the HR redesign step 3 (PRs #109–#113,
  2026-12-07): HR screens restyled, surveys, employee and manager journeys,
  Director results.
- Earlier, all merged: HR Waves 1–2 (#92–#100), HR UX audit (#101–#106), POS
  finance controls (#88, #90, #91), purchase finance (#86, #87, #89), roles by
  position (#74, #77, #78), Copy Center catalogue and paper (#81), hygiene
  (#82, #84, #85).
- **Built (2026-12-17): Discuss like WhatsApp**, module `his_discuss`, spec
  `docs/superpowers/specs/2026-12-17-discuss-whatsapp-look-design.md`, branch
  `feature/discuss-whatsapp-look`. Not on staging yet: it is a new module, so install it
  with `odoo-upgrade his_discuss --install` (its install hook imposes its own fr/ar words
  over mail's "Canaux"). Light mode only.
- **Built (2026-12-09): purchasing separation of duties**, spec
  `docs/superpowers/specs/2026-12-09-purchase-separation-of-duties-design.md`,
  plan `docs/superpowers/plans/2026-12-09-purchase-separation-of-duties.md`,
  3 PRs. Part 1 (#117): step log `his.purchase.step`, incompatible pairs,
  thresholds, Finance Head pays, Director co-signs. Part 2 (#118): dated stand-in
  record `his.standin` in `his_access_base` (an access administrator activates it
  with the written designation; a stand-in never does two steps of one file;
  Finance never stands in for Purchasing). Part 3 (the PR that adds this
  sentence): Finance's accepted changes, i.e. documents per supplier kind
  (company / individual / auto-entrepreneur), supplier reservations lifted one
  by one, purchase category chosen on the request (fixed assets = investment),
  Copy Center raw-material accounts and class 6 accounts for service categories
  (`his_purchase_finance/README.md`).
  - Staging had Part 1 only on 2026-12-09; the next image deploy of main upgrades
    the rest. `his_purchase_finance` AND `his_pos_finance` upgrade together (the
    Finance Head group moved between them). Finance Head / Director roles must be
    on real posts. No smoke test by role yet.
  - At the upgrade, suppliers already "Validated" keep their status, but order
    confirmation now checks the new documents per kind (an individual needs a
    tax existence certificate): list them for Finance first.
  - Defaults waiting for Finance: thresholds 100,000 / 1,000,000 / 1,000,000 DA
    (company settings), cash-box supplier payments exempt from "Finance Head
    only", "Training Services" has no class 6 account mapped.
- **In progress (2026-12-11): academic HR (Wave 3)**, spec
  `docs/superpowers/specs/2026-12-11-hr-academic-design.md`, plan
  `docs/superpowers/plans/2026-12-11-hr-academic.md`, decisions
  `docs/decisions/2026-12-11-academic-hr-scope.md`. Nine PRs. PR 1 removes
  `campus_teacher_management`, `campus_identity_bridge` and `insite_recruitment`:
  they are uninstalled on staging **before** that PR is merged (done 2026-12-11).
  PR 2 = the foundation: academic catalogue in `his_academic_base`; contract type
  **Vacataire** and the flag `hr.employee.his_is_vacataire` in `his_hr_base` (vacataires
  left out of leave accrual, QVP, turnover headcount, training gaps, the personnel register;
  their versions off the PC Paie sheet and the time clock); new module `his_hr_academic`:
  groups and roles by post (roles ship in the module, not in `his_role_catalogue`), the n8n
  import log `his.acad.import.submit` (key + content hash, savepoint per row), the FLP
  write-back queue (3 columns, exact dropdown values, newest value wins), hourly rate grids,
  the decision log `his.acad.step` (read by Faculty Affairs only until a process grants more)
  and its reason dialog, the service account `svc_n8n_academic`, and the W0 n8n error
  workflow (`deploy/n8n/`). PRs 1–2 merged (#120–#123) and installed on staging
  (`39b6308`); W0 is live in n8n. **No change is permitted on the live Google Sheets**
  (Director, 2026-12-11): n8n reads them only.
  PR 3 = documents: vendored `report_py3o` + its runtime in the image and CI, and
  `his_report_templates` (template screen under Settings, Template Designer group given
  by hand in Settings like admin rights, never by a post, since templates run code; ODT-only
  upload; check page in Arabic). A py3o report reads data as sudo: its `group_ids` are the
  gate, so every report showing pay or contracts must carry them. PR 3 merged (#124) and on
  staging (`0ab28b5`). HR-05 / HR-06 arrive with PR 5.
  PR 4 = process 01, academic recruitment (in `his_hr_academic`): teaching calls are
  `hr.job.his_academic` and their applicants follow `his_acad_state` (CV registered, form sent,
  in the CV pool, shortlisted, interview scheduled, validated / not validated, teaching sheet
  sent), apart from the staff pipeline; Faculty Affairs works academic applicants only and
  programme heads read them (group rules). Steps: personal application link
  `/his/acad/application/<token>` (no website needed, consent required, a re-submission
  before the shortlist replaces the answers, duplicates merged); teaching needs
  (`his.acad.need`, entered by programme heads, shortlist by Faculty Affairs, list validated by
  the programme head); interview booking on the staff slots with one common grid (survey
  `survey_acad_interview`, four scores out of 10) and a decision with a reason; the teaching
  sheet HR-03 (`his.acad.sheet`, default ODT in `his_hr_academic/report/`, PDF mailed in the
  teacher's language, need covered when all its modules are on sent sheets). W6
  (`deploy/n8n/w6_cv_pool.json`) imports the Faculty Affairs CV pool once: rows with both
  consents or active teachers; a row not kept leaves no personal data (its key is stored as a
  hash). `his_hr_academic_jobs` shows the academic form on `/jobs/apply/<call>` with CV
  upload and reCAPTCHA. PR 4 merged (#125) and on staging (`6a46ee2`).
  PR 5 = process 02, contract and file (in `his_hr_academic`): sending a teaching sheet (or
  applying an FLP row) creates `his.acad.contract` (HR-04 if any in-presence line, else HR-05;
  later lines and the Flipped part of a classroom teacher go on an HR-06 amendment) and, when
  the person has none, an employee with a **Vacataire** version over the semester (staff who
  teach keep theirs). Rates sit on the sheet lines, set when the contract is created and frozen
  after (Faculty Affairs may change them until the contract is generated). States: created,
  checked, generated (PDF + Word from the example ODTs `his_hr_academic/report/acad_contract_hr0*.odt`,
  institution block from the company's Arabic name/address and accreditation, signatory = the
  holder of the Academic Affairs director post), sent (portal account invited, six teacher pieces
  asked), documents → complete (Faculty Affairs check teacher pieces only; reminders every 3
  days, 5 at most), convened, signing → signed (`his.acad.batch`, returned by the director),
  copies, notified, handed (paper receipt). Badge: photo accepted → IT marks it ready on the
  employee's public profile → Faculty Affairs hand it over. Teacher portal `/my/teaching`
  (sheets, sent contracts, piece upload). W1 (`deploy/n8n/w1_flp_read.json`) reads the FLP tab
  of the live sheet and of the HIS test copy (read only) into `his.acad.import` (source `flp`);
  W1b (`w1b_flp_writeback.json`) writes the contract kind only to the **HIS test copy** and, for
  live rows, sends Odoo a **dry-run plan** (`report_plan`: cell, current → planned value) and
  writes nothing. Programme heads no longer read contracts (pay data).
  PR 6 = process 03, service done and pay (in `his_hr_academic`): W3
  (`deploy/n8n/w3_registrar_attendance.json`, daily, read only) brings the Registrar's progress %
  (`DW`) and teacher absences (`DY`) per course row onto the teaching line (Odoo never reads the
  day codes); an FLP row with in-class hours (`AR`) gets an annex 02 line on an HR-06 amendment,
  and its milestones (`AL` / `AX`) mark the line done. The pay run `his.acad.pay.run` (Academic
  HR > Teacher Pay) collects the lines of signed contracts, confirmed missions (QA) and flat fees,
  computes hours due (progress ≥ 100 % = planned hours, never extra; absences deduct
  `his_acad_absence_hours` each; under 100 % held for review or pro rata, a company setting),
  shows gaps that Faculty Affairs justify (reason, amount) or return to the programme heads,
  then generates the pay table (PDF from `report/acad_pay_table.odt`, xlsx), copies each
  vacataire's ID card and bank details plus the company's Moustachir agreement onto the run, and
  sends it to Finance (`group_acad_finance`, role "Academic Pay (Finance)"), who record each
  line's payment status; FLP lines queue that status for W1b (columns `AO` / `BA`). The portal
  shows each contract's payment status. Settings: Academic HR > Configuration > Teacher Pay
  Settings; mission rates: Configuration > Mission Rates.
  PR 7 = process 04, end of semester (in `his_hr_academic`, catalogue offer in `his_academic_base`):
  remarks on teachers (`his.acad.remark`, written by QA and Faculty Affairs, never edited, read by
  programme heads); the semester's courses offered (`his.academic.course` = group x module x mode,
  menu Configuration > Catalogue > Courses Offered) imported by W2 (`deploy/n8n/w2_catalogue.json`,
  by hand each semester) from the **Faculty Affairs** sheet's "Teachers Final Affiliation" tab named
  on the semester (**Catalogue Tab**; an existing module is only filled, a row that differs goes to
  review); the renewal (`his.acad.renewal`, menu End of Semester > Renewals): Faculty Affairs press
  **Open Renewal Survey** on the semester (needs the renewal deadline and the next semester), every
  teacher with a contract signed or later gets a mail and answers in `/my/teaching` until the
  deadline (continue yes/no, up to 6 ranked modules, half-days, weekly hours, comment; one reminder
  3 days before); a programme head decides Continue / Continue with a Condition / End the
  Collaboration (reason required), each mailed to the teacher; **Assign Modules** makes a draft
  teaching sheet of the next semester that follows the usual sheet -> contract flow; the semester's
  **Assignment Table** shows unassigned courses and **Needs for Unassigned Courses** makes one draft
  need per department; an end of collaboration gives IT a to-do (vacataires only), IT mark the badge
  disabled on the public profile, Faculty Affairs mark the file collected then archive it with its
  box (after the badge). The teacher's login and employee stay (attestations, PR 8).
  PR 7 merged (#130, `74d0ff1`) and on staging since 2026-12-13 (auto `-u`, rolled-back smoke 7/7).
  PR 8 = process 05, attestations (in `his_hr_academic`, menu Academic HR > Attestations), **reworked
  2026-12-14 (spec `docs/superpowers/specs/2026-12-14-hr-academic-real-templates-design.md`): on request,
  teaching only**. When a teacher asks, Faculty Affairs press **Generate an Attestation** for that teacher
  (teachers only); `his.acad.attestation` = one teacher x company, at most one open (not handed or cancelled)
  at a time; rows = the modules of the signed contracts of **ended** semesters, one per module, level,
  specialty and academic year (level and specialty from the group, else the module). Years before Odoo are
  added by hand as plain text (module, level, year) and print first. Checked needs at least one row, a level
  and a year on every row, the **date of birth** (filled from the employee, else typed) and the teacher's
  **Arabic name**. No missions, no hours, no "Supervisions to Complete", no yearly bulk, no render cron (the
  files render in the request). Signing batch, signed scan, Handed Over, file copy and portal unchanged.
  HR-07 (`report/acad_attestation.odt`) = the **real HIS attestation** (Arabic, from the Word file Faculty
  Affairs gave on 2026-12-14) on the HIS letterhead; its Word copy has no letterhead (the PDF is the paper).
  **Real templates (same branch)**: HR-04 = the real HIS classroom contract (articles 1-9, retyped from the
  PDF: **a native speaker must proofread it**) + a fees table under article 5 (module, hours, rate, amount:
  not on the paper; the rate is on no other document) + two signed pages (regulatory provisions, teacher
  internal rules). The HIS letterhead (page background: Republic/Ministry/HIS header on page 1, seal after;
  footer with address and accreditation) is on HR-03 (now A4 portrait), HR-04, HR-05, HR-06 and HR-07, not
  on the pay table. It is the **HIS** letterhead for every company. The generators (`make_*_odt.py`,
  `add_letterhead.py`, letterhead JPEGs) live in the git-excluded workspace `.superpowers/sdd/2026-12-11-hr-academic/odt/`.
  **Teacher pieces** = the real list: photo, ID card, crossed cheque, social security card, home-university
  authorisation, latest rank decision, last diploma (the CV is no longer asked: type archived). The
  authorisation and the rank decision are **renewed each academic year**: they count when accepted from 1 June
  of the contract's academic year (or after the contract was sent); sending a contract, and the reminder cron,
  open a new request; the file shows this year's request, not last year's paper. **Pay**: "Progress under
  100 %" defaults to **pro rata** (the contract's wording); existing companies set to pro rata by the migration.
  Migration 19.0.1.2.0 (pre: mission rows, "to complete", extra open drafts, mail template and print name; post:
  piece names en/fr/ar, CV archived and its empty requests deleted, yearly flags, pro rata).
  Teacher application intake (in `his_hr_academic`, spec
  `docs/superpowers/specs/2026-12-13-teacher-application-intake-design.md`): the academic form (personal
  link and `/jobs`) now requires rank, **highest degree** (`his_acad_degree`) and **weekly hours**
  (`his_acad_weekly_hours`, 3 to 12 or no limit), what Faculty Affairs sort on; required in the form only,
  so the imported CV pool keeps them empty. The pool list shows them and groups by rank, degree and hours.
  Both pages carry an HIS header (photo `static/img/teaching_hero.jpg`, Unsplash, credited in the README).
  A mail to a teaching call's alias becomes an academic applicant with its CV and gets the form link (tested).
  **Form v2 (2026-12-20, spec `docs/superpowers/specs/2026-12-20-acad-application-form-v2-design.md`)**: the
  academics' Spring '27 Google Form ("HIS FACULTY | RENEWAL FORM") in Odoo. Website form: name in Arabic, home
  university (108 + other), exact specialization, years of teaching, up to 3 modules each with taught before /
  in the specialization / language / years, "can't say yet" for hours and days, optional Campus+ part (shown
  only when a catalogue module has a digital or flipped course). The renewal survey asks the same per-module
  questions and "can't say yet"; it does NOT ask the profile or Campus+ questions (follow-up if HR wants to drop
  the Google Form for current teachers too). Languages taught = union of the wishes' languages. Old applicants
  keep 6 wishes and empty new fields; the W6 import keeps 6 wishes. **#177 merged and on staging
  (2026-12-20, auto -u, rolled-back smoke 16/16).**
  **Renewal answers to the Faculty Affairs sheet (2026-12-20, spec
  `docs/superpowers/specs/2026-12-20-renewal-sheet-writeback-design.md`)**: the renewal survey now asks the
  whole teachers' Google Form (profile for every answer; department, modules and Campus+ on yes; profile
  prefilled from the person and the latest application; profile/Campus+ shared with the application form
  through `his.acad.profile.mixin`). Each saved answer queues its row (`his.acad.sheet.row`, 365 cells built
  in `his_acad_sheet_row.py` with the form's own Arabic strings; **since the tab was rebuilt and linked to the
  form the same day: 125 columns A..DU, map verified on 10 Google-placed test answers**) when the next semester has a **Renewal Sheet
  Tab** (admin sets it; Spring 2027 = `SPRING 27 I RENEW ENGAGEMENT (Form)`); n8n W7 appends it to that tab
  of FACULTY AFFAIRS 26-27 (user approval 2026-12-20, this tab only). A
  changed answer appends a second row (latest wins). Test rows written on 2026-12-20 are to be deleted by
  Faculty Affairs; 11 test answers ("TEST ODOO MAP ...") were also sent to the Google Form itself and are
  in its Responses tab (owner of the form to delete).
- **Next planned work after that**: HR emails and PDFs. PDFs are to be built as LibreOffice
  templates on the engine of PR 3 (`report_py3o` + `his_report_templates`). Not started;
  it needs a spec first.

### Unmerged remote branches: do not merge blindly

| Branch | Why it is still there |
|---|---|
| `feature/meal-maintenance-rattrapage`, `meal_identity` | Its migration **erases meal wallets**. Do not merge without the POS/UI developer's answer. |
| `feature/pos-tva` | Superseded by the 9 % VAT work already on main. Stale. |
| `POS_and_maintenance`, `feature/besoin-achat`, `feature/roles-metier`, `them_fixing` | Collaborators' or old branches, never reviewed for merge. |
| `docs/handoff-2026-09-16` | The previous handoff, replaced by this file. Can be deleted. |

## 6. Open items and known gaps

Grouped by owner. Items from the notes are UNVERIFIED unless a PR number is given.

**Blocked on production go-live (needs the Director's OK)**
- Follow his-infra `prod/README.md` **in order**: it carries the staging hardening
  of 2026-12-17 into prod (pinned images, separate database roles from the first
  start, Traefik security headers and rate limits, Metabase read-only role and
  encryption key, n8n version, sizing for 60 users with `report.url`). The prod
  compose and database setup were tested locally on 2026-12-18.
- Set up **backups** (section 6 of that file). Set up mail with SPF.
- Seed prod: the importer must pass `default_code` and move the `INV-` sequence.
  HR data blockers: start dates, badge lengths, company per employee.
- Install the HR modules on prod, and repeat the staging data steps there
  (company details in Arabic, report footer, NIF label, OdooBot in fr_FR).
- Metabase on prod (key + dashboard numbers; the demo admin API key was deleted on
  staging on 2026-12-17, create none on prod). Migrate n8n (copy the encryption
  key, activate the workflows).

**Website (`his_website`), for the Director**
- Official vector logo (the site uses the repo's white PNG), the public e-mail address (none shown),
  the current programme list per faculty (his.edu.dz FR and EN lists differ), and the website's
  default language (still en_US; fr would change URLs already sent by mail).
- The job record "[FICTIF] Enseignants vacataires" shows "Remote" and no description: fill or archive.
- Portal tables (`/my/teaching`) overflow on phones; `/api/campus/version` answers 404 on staging since
  2026-12-11 (odoo-upgrade reports it as a failed check).

**Waiting on the business**
- **POS VAT**: `docs/validation_tva_caisse.md` sits **untracked** in the working
  copy. It awaits signatures and still says 19 %, while the code applies **9 %**.
  The document must be brought in line with the code before anyone signs it.
- HR data: PC Paie import format and rubric codes, 2027 public holidays, opening
  leave balances, ZKTeco personnel IDs and the turnstile feeder, real staff accounts.
- Purchasing grid, decision to confirm: cash-box supplier payments (CFIN/CDIR)
  are exempt from "only the Finance Head pays" (the POS procedure lets the
  holders pay; cash >= 1,000,000 DA is illegal anyway). Bank payments: Finance
  Head only.
- Purchase delegation grid decided 2026-12-09
  (`docs/decisions/2026-12-09-purchase-delegation-grid.md`): being built with
  defaults (see §5). Finance still owes 3 answers (stock entries, class 6
  sub-accounts, one item for two uses); thresholds default to 100,000 /
  1,000,000 / 1,000,000 DA, editable in Purchase settings.
- Purchase/finance decisions 5 (purchases on delivery note only) and 8 (asset
  fields). Six suppliers to validate. Finance logins.
- Copy Center real prices (P-16). Restaurant weekly delivery quantities.
  Small-bottle prices. Unconfirmed identity rules (A1–A5 check digit).

**Academic HR PR 4 (staging done 2026-12-13)**
- `his_hr_academic_jobs` is installed on staging (with the Director's OK; it brought `website`,
  `website_crm`, `website_crm_sms`, `website_sms`, `website_payment`, `website_mail`,
  `website_links`, `website_hr_recruitment`, `google_recaptcha`). `/jobs` answers, the public
  form `/website/form/crm.lead` is closed (404). Still open: the website shows Odoo's default
  theme ("Your Logo"), a HIS website theme is not done; reCAPTCHA keys are not set (Settings >
  reCAPTCHA), so the check is inactive.
- W6 ran once on staging (2026-12-13, workflow kept in n8n, manual trigger, inactive): 2,767
  sheet rows, 2,321 keys, **541 applicants in the CV pool**, 1,780 rows skipped with no personal
  data kept (1,718 no consent, 62 Excluded), 70 in **Needs Review** ("Same key, another name":
  left by the first runs, before one row per key). W6 now sends **one batch at a time** and
  **one row per key (the last in sheet order)**: in parallel, rows sharing a key raced on the
  same import record and every applicant touched the pool job's counter (serialization
  failures recorded as row errors).
- HR-03: done on 2026-12-15 (Faculty Affairs' own document, see the top of this file).
- W1 and W1b are **active** on staging every 15 min since 2026-12-13 (semester "2026-2027
  Automne" receives the FLP rows). The live sheet is only read; W1b writes only to the HIS test
  copy (C99-* fictional rows). 2026-12-13: the 23 teacher names of the FLP rows were loaded on
  staging as Teacher persons (name only: the sheet has no e-mail or phone), so the 26 rows with a
  teacher and a course are applied (23 contracts in state "created"); 17 rows still have no
  teacher or course in the sheet. On prod the teachers come from the
  go-live load, not from the FLP names.
- Every n8n call to `his.acad.import/submit` (W1 and W6) reaches Odoo **three times**, 5 s apart
  (the retry wait), each answered 200, with no error in n8n's log; a plain GET with the same
  retry setting is sent once. Harmless (a resent row is "unchanged") but not understood.
- Question for the Director: should a separate HIS-owned sheet mirror the values Odoo decides
  (contract kind, later payment status), since the live FLP sheet is never written?
- Real HR-04 (classroom contract) template; HR-05 / HR-06 were rebuilt from the Campus+ Word
  models as examples: Faculty Affairs check the wording and replace them from Academic HR >
  Configuration > Document Templates (upload needs the Template Designer group, given by hand).
  HR-06's payment wording is Flipped-specific.
- Company fields to fill per company (HIS, IRA, HTC): Arabic name and address, accreditation
  number and date (Settings > Companies > Teaching Contracts tab); a director post holder per
  company for the signatory.
- Teacher pieces asked of every vacataire (ID card, photo, diplomas, CV, bank details,
  employer authorisation): HR can edit the list (Document Types, flag "Teacher Piece").
- A cancelled contract whose kind was already written to the test copy keeps it there (the
  queue has no "blank" value).

**Academic HR PR 6 (needs the Director, HR or Faculty Affairs)**
- Three pay rules HR has not answered ship as company settings (Teacher Pay Settings): an absence
  deducts 1.5 h at the line's rate; progress under 100 % holds the line for review (other choice:
  pro rata); annex 02 hours = the FLP sheet's `AR`. HR to confirm. Question for HR: with pro rata
  an absence costs twice (no ✓ lowers the progress, then 1.5 h is deducted), and the Registrar's
  absence count still counts an absence made up later.
- Mission fees are the spec's grid (Mission Rates): Faculty Affairs to confirm the formula. A
  mission-only or flat-fee-only person (outside examiner) reaches Finance without ID / bank piece.
- 2026-12-13 (Director's OK): W3 imported and **active daily at 06:00 UTC** on staging (Registrar sheet
  read only, tab `FALL 26 I COURSES TRACKING` set on the Fall semester, W0 as error workflow). First run:
  329 rows, 44 applied (Digital rows change nothing), 285 in review (263 unknown teacher names: staging holds
  only the 23 FLP teachers; 22 with no teaching line). W1 re-imported in place (letters `AL AR AX`, one batch
  at a time): all 43 FLP rows re-applied, no duplicate, 10 annex 02 lines on 10 HR-06 amendments.
  Still to do: upload the Moustachir agreement and give the Finance post the role "Academic Pay (Finance)".
- Every n8n `submit` call reaching Odoo three times (see PR 4/5 notes) also applies to W3.
- One pay run per semester: a contract signed, or an annex 01 finished, after the pay table is
  not paid by that run (the table lists the contracts not signed yet). A supplementary run is a
  decision for the Director; until then Faculty Affairs pay those by hand.

**Academic HR PR 7 (needs the Director or Faculty Affairs)**
- 2026-12-13 (Director's OK): staging semester "2026-2027 Spring" created (05/02/2027 to 30/06/2027, dates
  picked by the lead engineer, **no renewal deadline yet**), Catalogue Tab `SPRING27 I Teachers Final
  Affiliation`; W2 imported (n8n, manual trigger, inactive, W0 error workflow, timezone UTC) and run once:
  **283 rows, 198 applied, 85 in review** (79 = a module title worded differently on another row of the same
  code, 37 modules; 5 column G not a module code; 1 no code). 277 courses, 36 groups. Faculty Affairs to clean
  the titles in their sheet (or fix the module by hand) and the 6 bad rows.
- Still open (Director): may a programme head "Continue" a teacher who answered no; renewals have no company
  field; which time zone the renewal deadline uses; the Spring 2027 dates and deadline on staging.
- First W2 run on staging (Director's OK): import the export, set the Faculty Affairs sheet id and
  the tab in its read node, W0 as error workflow, set **Catalogue Tab** on the Spring 2027 semester
  (create it first if missing), run once by hand. Spring layout only: the Fall 2026 tab has no module
  code (Fall comes with the go-live load).
- The renewal survey asks only continue, modules, half-days, weekly hours and a comment (approved
  2026-12-13); the HR-02 Google form's other blocks are not asked.
- A line of an assigned sheet takes group, mode and hours from the next semester's course only when
  the module has exactly one course there; otherwise the programme head picks the group (a line
  without a group covers a course only when it is the module's only one).

**Academic HR real templates (2026-12-14, needs the Director or Faculty Affairs)**
- HR-04 Arabic was retyped from a PDF: a native speaker proofreads it (two edits: "يكمن" written "يكون",
  article 9 bullets joined). The fees table under article 5 is not on the real paper: keep or remove.
- Absence cost with pro rata: an absence lowers progress **and** deducts 1.5 h (counted twice); the rules sheet
  sanctions absences with fewer modules, not money. HR to say whether "Hours Deducted per Absence" becomes 0.
- The letterhead follows the record's company once `his_hr_documents` is installed and the company has a document
  code (2026-12-21; HTC/IRA letterheads are cut from HR's forms until HR sends blank ones); the
  Moustachir agreement number SR0005/2025 is written in HR-04/05/06 for every company.
- Word copies of HR-04/05/06/07 have no letterhead (the page background is lost in Word) but keep its margins.
- Attestations open before the update keep their old bilingual files until regenerated (only "generated" ones
  can be); a teacher with two attestations signed or with the director makes the update log an error and the
  unique index fail: hand over or cancel one first. Before deploying, list reports with an uploaded custom
  template (`py3o_template_id`) on the attestation, contracts and sheet: an old HR-07 reads removed fields.
- Still missing from Faculty Affairs (HR-03 received 2026-12-15): approval of HR-05/06 wording, IRA/HTC company data,
  the stamp, the HIS-Moustachir agreement itself (the file given is the teacher's adhesion form).
- HR-04 / HR-05 / HR-06 print the year range "2026-2027" in Arabic paragraphs without direction marks, so
  LibreOffice shows "2027-2026" (HR-07 wraps it in U+2066..U+2069). Asked: change the contracts too or keep the
  Arabic reading order?

**Teacher application intake (go-live, nothing done on a server yet)**
- Staging: archive the test modules TST101 to TST110 ("Module fictif"), they show on the public form.
- The Fall modules (S1, S3, S5) are missing from the catalogue: the Fall 2026 tab has no module code, so W2
  cannot load them; they come with the go-live load, or Faculty Affairs add codes to that tab.
- Faculty Affairs create a teaching call ("Teach at HIS"); an admin publishes it and sets its alias to
  `career` (Faculty Affairs cannot publish a call or set its alias). **Only prod carries the `career` alias**:
  staging tests with another alias (e.g. `career-test`) or its own mailbox, otherwise a server that polls the
  same mailbox takes the CV and the other never sees it.
- Prod: forward career@his.edu.dz (teacher CVs only, confirmed 2026-12-13) to the Odoo mailbox keeping the
  `To` header; replace the Google Form link on his.edu.dz/en/our-teachers with the `/jobs` call; close the
  Google Form with a message pointing to it.
- Each semester: a module the Registrar drops stays on the form until Faculty Affairs archive it (the
  catalogue import never archives).
- Open: where the "HIS CAREER" form answers land (owner of the form to check its Responses tab); if found,
  import them into the CV pool before closing the form. The existing pool has no degree or hours (the
  Faculty Affairs sheet has no such column).

**Engineering gaps (ours)**
- Security: any internal user without a maintenance group can read every
  `maintenance.request`. Not fixed. Fixing it changes access rules, so it needs
  the Director's OK.
- Copy Center bulk-price tours fail on main. CI does not run tours.
- Till RPCs do not check that the caller belongs to the till (deferred minor from
  POS finance).
- `main` has no branch-protection ruleset. Keys pasted in chat in September have
  not been confirmed as rotated. (Security audit 2026-09, `docs/audit/`.)
- The root `README.md` module table and the CRM demo scripts are stale.
- Staging: port 3000 is open for webhooks, a risk to review. Dokploy on staging
  (0.29) is behind prod (0.30).
- Record decisions in `docs/decisions/` (one dated file each).
- Metabase headcount questions: filter out contract type **Vacataire** (hourly teachers,
  academic HR). Done in Metabase, not in the repo; not done yet.
- Staff meal entitlements: none exist today (meal credits come only from a POS purchase),
  so vacataires need no guard there. A future staff entitlement must filter `his_is_vacataire`.
- Pay sheet: `_his_on_sheet` reads the version in force on the last day of the month, so a
  staff member who becomes a vacataire mid-month drops out of that whole month's PC Paie sheet.
  HR to decide (pre-existing behaviour).

## 7. Traps that cost real time

1. **A restart never upgrades.** A stale schema shows an *empty page*, and the
   log says "column does not exist". Always run `-u`.
2. A record that belongs to another module is written on **first install only**
   (`noupdate`). Change it with a migration or `post_init_hook`. Write the
   migration *before* bumping the version.
3. Any new field on a model the till loads (`pos.config`, `res.users`,
   `hr.employee`) must be readable by a plain POS user or carry `groups=`.
   Otherwise the **till stays blank**.
4. Tests run as superuser. Test access with `with_user(...)`, `invalidate_all()`
   and `Form` under the real role.
5. The CI language test is strict: every term needs English source + `fr.po`,
   including the labels of redeclared fields and of new `_inherit` models.
6. `--test-tags` without `-u` or `-i` runs 0 tests. The 400-test floor catches this.
7. wkhtmltopdf with 2 workers deadlocks. Use 4 workers and
   `report.url = http://127.0.0.1:8072`.
8. Odoo 19 does not filter one2many reads by record rules. A group `ir.rule` on a
   model whose core rules are only global becomes the user's *whole* read scope.
9. Mail: under `mail.mail.force.send.limit` sending is synchronous. The mail cron
   is hourly. A `reply_to` on a template opens a *new* helpdesk ticket. A
   routing failure marks the mail read and loses it, so check `mail_mail`.
10. `createdb -T` does not copy the filestore, so assets return 500. Copy the
    filestore too, or delete the `/web/assets/%` attachments.
11. POS: a `--` inside an XML comment kills every till. An open POS session
    blocks tax edits, so close the tills before `-i`.
12. CSS: Odoo's Bootstrap build drops the `bs-` prefix on custom properties.
    rtlcss flips `text-align`, so use `/*rtl:ignore*/`. **Verify UI by rendering
    and looking**, not by a clean compile.
13. Prod server: sshd keeps the *first* value it reads, Docker bypasses ufw (use
    `DOCKER-USER`), and `routers: {}` disables Traefik's file provider.
14. Never `git checkout` the Dokploy compose file on a server: it contains
    injected Traefik labels.
15. A bad `models.Index`/`UniqueIndex`/`Constraint` definition does NOT fail the install or CI:
    Odoo logs `ERROR odoo.schema: ...` and goes on without it. Grep test logs for
    `odoo.schema` (2026-12-11: an unquoted `column` keyword silently dropped an index).
16. Staging `odoo-upgrade` still checks `/api/campus/version`, which Campus+'s removal
    turned into a 404: it reports "ECHEC" on every run until the check is updated on the
    VPS (his-infra). The upgrade itself is fine when `-u : code 0`.
17. In Odoo 19 `base.group_user` implies `base.group_no_one`: an ACL line granted to
    `group_no_one` (as OCA `report_py3o` does on `py3o.template`) is granted to **every
    employee**. `his_report_templates` closes it with a global record rule; never install
    `report_py3o` without it.
18. A Word `.docx` carries no py3o fields: templates are LibreOffice `.odt` with **user
    fields** named `py3o.<expression>` (an input field prints literally). In an Arabic
    paragraph LibreOffice needs `fo:text-align="end"` with `rl-tb` to sit on the right.
19. **Installing `website` breaks every public page that renders `web.frontend_layout` from a
   plain route** (500, `KeyError: 'website'`): website overrides that layout and only routes
   declared `website=True` get its variables. Declare public pages `website=True,
   multilang=False` (no language prefix on their form actions, no language redirect).
   `website` also auto-installs `website_crm` (public lead form) and opens its app to every
   employee: see `his_hr_academic_jobs`.
20. **Odoo 19 `hr.employee` user link moves the employee's work contact to the user's partner**
   (`_sync_user`), so a person's `partner_id` may no longer be the login's partner. Find a
   staff member's person through `user.employee_ids.person_id`, not only the partner.
21. A non-stored compute used in a template must carry `@api.depends_context("lang")` when it
   reads translated labels: otherwise reading it once (a file name) in the user's language caches
   it, and the Arabic render prints French labels. QWeb refuses `t-field` on a `<td>`: wrap it in
   a `<span>`.
