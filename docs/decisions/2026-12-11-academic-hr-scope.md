# 2026-12-11: Academic HR scope, Campus+ and InSite removed

Status: **decided** by the Digital Transformation Director, 2026-12-10 and
2026-12-11. Full design: `docs/superpowers/specs/2026-12-11-hr-academic-design.md`
(section 5). Plan: `docs/superpowers/plans/2026-12-11-hr-academic.md`.

## Context

The academic HR unit (Faculty Affairs) runs the teacher cycle from Google Sheets,
Google Forms and Word documents. The drawio TO-BE (`RH_ACAD_TOBE_00..05`, v2,
2026-12-07) turns it into five processes in Odoo: recruitment, contract and file,
service done and pay, end of semester, attestations.

Campus+ now runs its own recruitment outside HIS. Its modules only brought the
applicant crash (one2many fields on `hr.applicant` without `groups=`) and a public
unauthenticated intake endpoint.

## Decisions

| # | Decision |
|---|---|
| D1 | Campus+ is a separate entity: `campus_teacher_management` and `campus_identity_bridge` are removed. The recruitment data in Odoo is worthless: **no backup, no export**. |
| D2 | `insite_recruitment` is removed (no data). |
| D3 | The Campus+ FLP sheet is read by n8n on its live tab, keyed on `HIS_ID`. Odoo owns contracts and payments and writes back only the contract column and the two payment-status columns. Flipped pay is the module's domain rate, not the grade. |
| D4 | Academic recruitment reuses the staff recruitment mechanisms (the Wave 1 "staff only" rule is lifted for this track). |
| D5 | Teachers are employees with a new contract type "Vacataire". |
| D6 | The academic catalogue is imported from the Registrar sheet each semester. |
| D7 | n8n brings outside data in, writes the FLP columns back and raises an error alert. Notifications, transmission to Finance, attestations and archiving stay in Odoo. |
| D8 | Programme heads see all teachers. |
| D9 | Documents come from LibreOffice templates through OCA `report_py3o`. |
| Q2 | Annex 02 (the in-class part of a Flipped course) is an amendment created in Odoo; its hours come from the Registrar attendance. |
| Q5 | Law (DSP) Flipped/Digital modules use the LAW-EDU rate. |
| Q6 | The CV pool is imported for rows with consent plus active teachers only (Law 18-07). |
| Q7 | The Registrar keeps its course-tracking sheet for the first semester; n8n imports it; attendance entry moves into Odoo afterwards. |
| Q8 | The 9-digit faculty number stays as a secondary ID next to the HIS matricule. |
| Q9 | All teaching modes are in scope: Classroom, Enhanced, Live, Flipped, Digital. |
| Roles | RH académique = Faculty Affairs; Responsable pédagogique = Registrar and department heads (they validate the shortlist); Directeur pédagogique = Academic Affairs director; Resp. qualité / PFE = QA; Resp. Campus+ = Campus+ team. |
| Badge | IT disables the badge and access at the end of the collaboration (drawio 04 Δ6): kept. |
| Go-live | Spring 2027 is the first semester run fully in Odoo. Fall 2026 and Cohort 02 are loaded once as history and never written back. |
| Contracts | One main contract per teacher and semester (HR-04 with any in-presence line, else HR-05); later additions, Flipped courses of a classroom teacher and every annex 02 are HR-06 amendments. |
| Exclusions | Vacataires stay out of leave accrual, the monthly pay sheet, time anomalies, QVP, training needs, staff meals and Metabase headcounts, and out of the personnel register until the lawyer says vacation contracts belong in it. |
| Speakers | The speakers list is entered in Odoo as a teaching sheet; contract kind HR-06. |
| Annex 02 rate | The PROF row (4,450 / 5,050 / 5,450 DA/h), as the FLP sheet does. |
| Online Jobs | Teachers apply on `/jobs` (`website_hr_recruitment`) through a small academic application page. Replaces the Google hiring form. |
| Portal | Teachers are portal users: teaching sheets, contracts, payment status, attestations, uploads, renewal survey. Replaces emailed links and the Google renewal form. |

## Update, 2026-12-11 (later the same day)

- **No change is permitted on the live Google Sheets** (production sheets, sensitive data).
  This supersedes the write-back part of D3/Q3: Odoo keeps the values it decides in its
  write-back queue; no workflow writes to a live sheet.
- **Write-back test (option C):** a HIS-owned test copy of the FLP layout with fictional rows
  receives the real writes; on the live FLP sheet the write-back runs as a dry run that only
  reports the cells it would change. Writing to the live sheet would need a new decision.

## Consequences

- Staging: the three modules are uninstalled and the applicants of the
  "Campus+ Teacher" job deleted **before** the removal is merged (a merge
  redeploys staging with an image that no longer carries their code). Prod never
  had them.
- `his_hr_recruitment` loses its "Campus+ job cannot be a staff job" check.
- The academic work is delivered in nine PRs (spec section 16).
