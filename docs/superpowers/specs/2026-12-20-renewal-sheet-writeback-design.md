# Renewal answers written to the Faculty Affairs sheet — design

Date: 2026-12-20. Modules: `his_hr_academic`, n8n workflow `deploy/n8n/w7_renewal_sheet.json`.

## Intent

Faculty Affairs work in the Google Sheet "FACULTY AFFAIRS 26-27", tab **"SPRING 27 I RENEW ENGAGEMENT
(Form)"**, laid out like the answers of their Google Form "HIS FACULTY | RENEWAL FORM". The renewal now
happens in Odoo (teacher portal, `/my/teaching/renewal/<id>`). Each answer must land in that tab as one
row, in the sheet's own format, so Faculty Affairs keep working in their sheet and the Google Form can be
retired.

User decisions (2026-12-20):
- Only the **renewal** answers go to this tab (not the website applications).
- The user got approval to **write to this tab directly** (no test copy; test rows are deleted later). This
  lifts the 2026-12-11 "no write to a live sheet" rule for this tab only. The n8n service account
  `n8n-sheets@n8n-campus-sheet-12.iam.gserviceaccount.com` is Editor on the spreadsheet (user, 2026-12-20).
- Go with my recommendations, no further questions.

## Goals

1. The renewal survey asks every question of the Google Form: profile (name in Arabic, phone, academic
   rank, home university or other, exact specialization, years of university teaching), continue yes/no,
   weekly hours / can't say yet, days / can't say yet, **department**, up to 3 modules with their four
   questions, the Campus+ part. Profile is required for every answer (the Google Form asks it before the
   continue question); modules, hours and Campus+ only for "yes".
2. Each saved answer queues one sheet row built by Odoo (all mapping rules in Odoo, tested there).
3. n8n W7 appends the queued rows to the tab and confirms them; nothing else is written anywhere.

## Non-goals

- Website applications (`/jobs`, personal link) are not written to this tab.
- No update of a row already written: a changed answer appends a new row with a newer timestamp
  (Faculty Affairs read the latest row of a teacher). Locating and rewriting a row would need a key
  column the tab does not have.
- No change to the tab's structure (no added column).

## Update 2026-12-20 afternoon: the tab was rebuilt

Faculty Affairs rebuilt the tab and linked it to the Google Form: it now has **125 columns (A..DU)** in the
form's current order, and the "other university" text has its own column (H). The map below was replaced
by the one in `his_acad_sheet_row.py`, **verified on 10 test answers placed by Google itself** (214 cells:
every department block, every Campus+ block, profile, availability and the general Campus+ questions).
Google Forms and W7 both append to this tab. The table below is the first (365-column) layout, kept for
history.

## The tab (read 2026-12-20 morning, header only + the one existing row's answer kinds)

365 columns (A..NA). Built like a Google Forms response sheet: questions in form order, questions added
later appended at the end, old grid columns (`… [option]`) left in place and never written.
Confirmed by the one existing row (an MI teacher): MI module columns N/AW/CF, taught AU/CD/DN, years
AV/CE/DO, in-specialization ME/MF/MG, language MV/MW/MX, Campus+ MI block KM..KT. The other blocks follow
the form's department order (ST, SEGC, SHS, DSP), which is how Google Forms appends columns.

| What | Column(s) |
|---|---|
| Timestamp | A |
| Name in Arabic, Latin name, e-mail, phone, rank, university, specialization, years | B, C, D, E, F, G, H, I |
| Continue | J |
| Weekly hours, days, department | K, L, M |
| MI modules / taught / years / in spec / language | N AW CF / AU CD DN / AV CE DO / ME MF MG / MV MW MX |
| ST | DP DS DV / DQ DT DW / DR DU DX / MH MI MJ / — |
| SEGC | DY MT MU / FV HT JQ / FW HU JR / MK ML MM / MY MZ NA |
| SHS | JS JV JY / JT JW JZ / JU JX KA / MN MO MP / — |
| DSP | KB KE KH / KC KF KI / KD KG KJ / MQ MR MS / — |
| Campus+ interested, Campus+ department | KK, KL |
| Campus+ blocks (module, taught, in spec, years) × 2 | MI KM..KT, SHS KU..LB, SEGC LC..LJ, DSP LK..LR |
| Flipped level, definition, redesigned, concerns, handling, recorded, comfortable | LS, LT, LU, LV, LW, LX, LY |
| Levels Arabic / French / English, tools | LZ, MA, MB, MC |

Values are the Google Form's own strings (Arabic): continue, rank, hours ("can't say yet" text), days
(Arabic day names joined with ", ", or the "depends on my timetable" text), department labels, yes/no
(`نعم`/`لا`), language labels, years 0–9 / `أكثر من 10 سنوات`, university years (`لاتوجد لدي خبرة في التعليم`
for 0), flipped levels, language levels, tool labels (joined with ", "). A module is written
`<level>-<name>` (level = first part of the group of one of its courses, e.g. `L3`; no course: the name
alone): the catalogue's names are the form's options without the level and with small case differences.
Timestamp: answer time in Africa/Algiers, `YYYY-MM-DD HH:MM:SS`, written with USER_ENTERED (Sheets makes it
a date). A rank with no form option (Professional) is written with its Odoo label.

Wishes (3 at most in total) go to the block of their module's department, in rank order. A department
without a block in the tab (EDU) is written in M by its name, its modules are not written. The department column M is the answer's department.
Campus+: KL = department of the first online wish; each online wish goes to its department's Campus+ block
(2 slots); ST has no Campus+ block (an ST online wish is not written).

## Odoo

- **Shared answers**: the profile and Campus+ fields and their validation move from `hr.applicant` to an
  abstract mixin `his.acad.profile.mixin` (same field names, so no schema change for applicants), inherited
  by `hr.applicant` and `his.acad.renewal`. The renewal also gets `his_acad_phone`, `his_acad_grade` (rank),
  `faculty_id` (department), `answered_at` (Datetime) and `online_wish_ids` (wishes with `online`).
- **Survey page**: the profile and Campus+ sections of the application form become sub-templates used by
  both pages. Prefill when the teacher has not answered yet: name in Arabic, rank, phone and specialty from
  `his.person`; university, specialization and years from the teacher's latest academic application
  (`his_acad_person_id`).
- **Queue** `his.acad.sheet.row`: renewal, values (JSON list of 365 strings), state pending / done /
  superseded / error, attempts, last error. Queued when an answer is saved (a pending row of the same renewal
  is superseded). n8n calls `pending(limit)` → `[{id, key, values}]` (key = timestamp|e-mail, for the
  duplicate check), and `confirm(done_ids, errors)`: five failures → error + a to-do for Faculty Affairs.
  Only the integration account (or superuser) calls them. Faculty Affairs read the queue (menu under
  Configuration, like the FLP write-back).

## n8n W7 (`deploy/n8n/w7_renewal_sheet.json`)

Every 15 minutes, never twice at once (timeout 10 min): `pending` → if none, stop → read columns A and D of
the tab → drop the rows whose `timestamp|e-mail` is already there (a previous run wrote them but could not
confirm) → `values.append` on `'SPRING 27 I RENEW ENGAGEMENT (Form)'!A1`, USER_ENTERED, INSERT_ROWS → confirm
all ids (written now or already there). The only write node is hard-wired to the FACULTY AFFAIRS 26-27 id
and this tab. Error workflow W0. Credentials by name (`Odoo - svc_n8n_academic`, `Google - HIS academic
(HTTP, Sheets)`).

## Decisions after the builder check (2026-12-20, mine; the user asked not to be prompted)

- Value strings are copied from the Google Form's own data into constants of `his_acad_sheet_row.py`.
  Rank: PROF, MCA, MCB, MAA → their form options; MAB and VAC → `أستاذ معيد / مستخلف / متربص / مؤقت`; PHD →
  `طالب دكتوراه أو دكتور متخرج`; PRO → its Odoo label in Arabic.
- K: the number of hours as is (the renewal keeps its 1–40 box); "can't say yet" → the form's text.
- Campus+ block order: slot 1 (module, taught, in spec, years) then slot 2 (confirmed by the header).
- Which renewals: only those whose **next semester** has a **Renewal Sheet Tab** (new semester field, set to
  `SPRING 27 I RENEW ENGAGEMENT (Form)` on Spring 2027). The queue line carries the tab; W7 refuses a tab
  whose name does not end with `RENEW ENGAGEMENT (Form)`.
- The spreadsheet id is a placeholder in the repo JSON (`SET-THE-FACULTY-AFFAIRS-SHEET-ID`, like the other
  live sheets); the import script sets it.
- Duplicate check: Odoo sends the timestamp as a Sheets serial number (days since 1899-12-30); W7 reads A
  unformatted and D, and skips a row whose serial (to the second) and e-mail are already there.
- D = the person's e-mail; profile answers are not copied back to `his.person`; no backfill of renewals
  answered before this change.

## Approaches considered

1. **Odoo builds the row, n8n appends it (chosen).** Every rule is in Odoo and tested; n8n stays plumbing,
   like W1/W1b.
2. n8n maps Odoo fields to columns: rules in n8n code nodes, untested, and duplicated column knowledge.
3. Odoo writes to Google directly: a second Google integration with its own key in Odoo; the team chose
   n8n as the only bridge to the sheets.

## Left to the builder

Labels and help texts (English source + fr/ar), section order on the survey page, queue list/form layout,
test fixtures.

## Risks

- The column map is inferred for ST, SEGC, SHS and DSP from the form order (MI is confirmed by data). If
  Faculty Affairs find a value in the wrong column, the fix is one line in the map.
- A changed answer appends a second row for the same teacher.
