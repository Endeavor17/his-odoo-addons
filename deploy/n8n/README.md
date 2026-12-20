# n8n workflows of the academic HR

Spec: `docs/superpowers/specs/2026-12-11-hr-academic-design.md` (section 12). n8n is plumbing
only: it moves rows between the outside sheets and Odoo. Every business rule lives in Odoo
(`his_hr_academic`) and is tested there.

Instance: `n8n.his.edu.dz` (plain docker-compose on the staging VPS). The JSON files here are
exports **without secrets**: credentials are referenced by name only. Never commit a key.

## Credentials (created in the n8n UI, never in this repo)

| Name | Type | What |
|---|---|---|
| `Odoo - svc_n8n_academic` | Header Auth | `Authorization: Bearer <API key of svc_n8n_academic>`. The key belongs to the `svc_n8n_academic` user (service account, role `n8n Academic Service`, group Academic Integration only) and is stored only here. |
| `Google - HIS academic (HTTP, Sheets)` | Google Service Account, **"Set up for use in HTTP Request node" on, scope `https://www.googleapis.com/auth/spreadsheets`** | Same service account and key, for the HTTP nodes of W1 / W1b (the Sheets API by column letter). Without the HTTP option n8n sends no usable token and Google answers 403 (seen on staging 2026-12-12). Created by a script that posts the JSON key to n8n without printing it. |
| `Google - HIS academic` | Google Service Account | Sheets API. **Viewer** on the live Campus+ FLP sheet, the Registrar sheet and the Faculty Affairs sheet; **Editor on the HIS test copy only** (`FLP – TEST (HIS)`). No change is permitted on the live sheets (Director, 2026-12-11): the service account was shared as Editor on the FLP sheet on 2026-12-10 and must be **downgraded to Viewer** before W1b is activated (the Director does it in the sheet's Share dialog; check it with a read-only Drive permissions list, never with a test write). Added by the Director. |

### Minting the Odoo key (once per database)

Odoo's own screen only makes keys for the logged-in user, and the service account has no
password. An administrator mints it from an `odoo shell` on the server and sends it straight
into the n8n credential, never printing it:
`env["res.users.apikeys"].with_user(env.ref("his_hr_academic.user_svc_n8n_academic")).sudo()._generate(None, "n8n academic", None)`
(no scope, no expiry; revoke it from the user's form to rotate). Check first that no other
account already uses the login `svc_n8n_academic`.

## Workflows

| File | Name | Trigger | What it does |
|---|---|---|---|
| `w0_error_alert.json` | HIS academic - W0 error alert | Error Trigger | Posts the failing workflow, the error and the failing node (or `trigger`) to `his.acad.import/report_failure`. Odoo keeps one error row per workflow and failing node, logs each repeat in its chatter, and gives Faculty Affairs one open to-do. Set W0 as the **error workflow** of every academic workflow. If Odoo itself is down, the failure stays in n8n's execution list. |

| `w6_cv_pool.json` | HIS academic - W6 CV pool (one-off) | By hand | Reads the Faculty Affairs tab `DATA BASE CVs` (**read only**) and sends one row per key (the last one in sheet order) to `his.acad.import/submit` (source `cv_pool`, batches of 50, **one batch at a time**: in parallel, rows of one key raced on the same import record and every applicant updates the pool job's counter). Row key = personal e-mail, else professional e-mail, else `name:<Full Name (FR or AR)>\|<Phone>`, lower case (`-` counts as empty; a row with none of them is not sent); Odoo stores only its SHA-256. The same key with another name goes to **Needs Review**, never overwrites; a row whose consent is withdrawn erases its pool applicant. Odoo keeps a row when both consent columns are `Yes` or `Status` is `Active`, never `Excluded` (R4-3), as an applicant `In the CV Pool` on the call "Teachers – CV pool"; a row it does not keep leaves no personal data (only its hash). Re-running sends unchanged rows for nothing. Set the sheet id in the Google Sheets node before the run. **Run only with the Director's OK.** |
| `w2_catalogue.json` | HIS academic - W2 Catalogue (Faculty Affairs) | By hand, once per semester | Reads the semester's **Teachers Final Affiliation** tab of the **Faculty Affairs** sheet (**read only**, `values.get A2:P2000`, `UNFORMATTED_VALUE`; the tab is in the Faculty Affairs sheet, not the Registrar's) and sends columns `A`–`P` only (never the teachers of past years nor their availability, columns `Q` onwards) to `his.acad.import/submit` (source `registrar_catalogue`, key `tab|G|E|N`, batches of 50, one batch at a time). Odoo maps the tab to the semester whose **Catalogue Tab** has that name and creates or updates the module (code `G`, title `F`, department `C`, unit `H`, hours `I`/`J`/`K`, weeks `M` ÷ `L`), the group (`E`) and the course offered (`N` method, total hours `M`); several codes in `G` give one course each. Spring layout only (the Fall 2026 tab has no module code). Set the sheet id and the tab in the read node before running. **Runs only with the Director's OK.** |
| `w3_registrar_attendance.json` | HIS academic - W3 Registrar attendance | Every day at 06:00 UTC | Reads the Registrar course-tracking tab of the semester (**read only**, Sheets API `values.get A4:DZ1000`, `UNFORMATTED_VALUE`) and sends one row per course (key `tab|method|group|module|teacher`, lower case, spaces collapsed; the first row of a key wins) to `his.acad.import/submit` (source `registrar_attendance`, batches of 50, **one batch at a time**). Cells: `A` method, `B` group, `C` module title, `D` teacher, `DW` progress %, `DY` teacher absences; Odoo never reads the day codes (Director, 2026-12-12). Odoo maps the tab to the semester whose **Registrar Attendance Tab** has that name, matches the teacher like W1 (unknown name -> **Needs Review**, Choose the Teacher) and the line by mode, module and group (Flipped rows -> the annex 02 line, Digital rows change nothing). Set the Registrar sheet id and the tab name in the read node before activating. **First run only with the Director's OK.** |

| `w1_flp_read.json` | HIS academic - W1 FLP read | Every 15 min | Reads the FLP tab `COHORT 02 Profs Finances` of the **live** FLP sheet and of the HIS **test copy** (both **read only**, Sheets API `values.get A1:BC1000`) and sends every row with a `HIS_ID` (column BC) to `his.acad.import/submit` (source `flp`, batches of 50). Cells go by **column letter** (`B C D G I J K L M O W AC`, and since PR 6 `AL` annex 01 done, `AR` annex 02 in-class hours, `AX` annex 02 done), because the sheet repeats some header names. Odoo decides (R5-5..R5-8): a row with a teacher and a course becomes a Flipped line on the teacher's FLP teaching sheet for the semester ticked **Receives FLP Rows**, then a contract (HR-05) or an amendment (HR-06); an unknown teacher name goes to **Needs Review** (Faculty Affairs click *Choose the Teacher*, the choice is kept for that `HIS_ID`); a row changed after its contract was generated goes to review, never changes the contract. Set the live sheet id (`SET-THE-LIVE-FLP-SHEET-ID`) before activating. **First run only with the Director's OK.** |
| `w1b_flp_writeback.json` | HIS academic - W1b FLP write-back | Every 15 min (**never twice at once**: 10 min timeout) | Takes `his.acad.writeback/pending`, reads both sheets, then: a `HIS_ID` of the **test copy** is written there (column X / AO / BA, the only write node, hard-wired to the test copy id, refused unless its title is `FLP – TEST (HIS)`) and confirmed; a `HIS_ID` of the **live** sheet gets a **dry-run plan** (cell, current value, planned value) sent to `his.acad.writeback/report_plan` and stays pending: **nothing is written to the live sheet**; a `HIS_ID` in neither sheet is reported as an error (five errors raise a to-do). Odoo's queue is the record. **First run only with the Director's OK.** |

| `w7_renewal_sheet.json` | HIS academic - W7 renewal answers to the Faculty Affairs sheet | Every 15 min (timeout 10 min, never twice at once) | Takes `his.acad.sheet.row/pending` (one row per saved renewal answer whose next semester has a **Renewal Sheet Tab**; Odoo builds all 365 cells, `his_acad_sheet_row.py`), reads columns A and D of that tab (unformatted), drops the rows a previous run already appended (same timestamp serial to the second + e-mail), **appends** the others to the tab of the **FACULTY AFFAIRS 26-27** sheet (`values.append`, `USER_ENTERED` so that A is a date, `INSERT_ROWS`), then confirms all ids. Refuses a tab whose name does not end with `RENEW ENGAGEMENT (Form)`. The append is not retried (a retry could write twice); a failure goes to W0 and the rows stay pending. Set the spreadsheet id (`SET-THE-FACULTY-AFFAIRS-SHEET-ID`) in the two Google nodes at import. **Writes to a live tab: allowed for this tab only (user, 2026-12-20).** |

W2 (catalogue) and W3 (Registrar attendance) are above. Rules
they must follow:

- Odoo endpoint: `POST <odoo>/json/2/<model>/<method>`, JSON body = the method's keyword
  arguments, header `X-Odoo-Database`, credential `Odoo - svc_n8n_academic`.
- Batches of 50 rows, HTTP retries (3 tries, 5 s apart), error workflow = W0.
- W1b must **never run twice at the same time**: one schedule trigger only, a workflow
  timeout shorter than the schedule interval, and no manual run while it is active. Two
  overlapping runs could write an older value after a newer one.
- **No workflow writes to a live sheet** (Director, 2026-12-11: production sheets with
  sensitive data). **Exception (user, 2026-12-20):** W7 appends rows to the Faculty Affairs tab
  `SPRING 27 I RENEW ENGAGEMENT (Form)` (the service account is Editor on that spreadsheet). The write-back is proven on a HIS-owned **test copy** of the FLP layout
  holding fictional rows only (W1b writes there, columns X / AO / BA keyed on `HIS_ID`), and
  rehearsed on the live FLP sheet in **dry run**: W1b reads it, computes the cell and the
  old → new value it would write, sends that plan to Odoo, and writes nothing. Writing to the
  live sheet would be a later, explicit decision of the Director.

W1b's only write node targets the test copy id written in the export; never paste the live id
into it (the live id goes into the two read nodes only). Viewer access on the live sheet is
what makes a mistake there harmless.

W1 and W1b read Google through HTTP nodes with the predefined credential type `googleApi`
(`Google - HIS academic (HTTP, Sheets)`, see the credentials table).

## Importing a workflow

1. n8n UI > Workflows > Import from file, or `POST /api/v1/workflows` with an n8n API key.
2. Check the URL and `X-Odoo-Database` header of each HTTP node (staging: `miniodoo.his.edu.dz`,
   `his_dev`; prod differs).
3. Select the credentials by name, save, activate. **W0 too:** n8n 2.x only runs published
   (active) workflows in production, error workflows included; an inactive W0 never fires.
4. W0 was tested on staging on 2026-12-11 with a temporary workflow failing every minute:
   Odoo received one `n8n_failure` row per workflow and failing node, with the execution link.
