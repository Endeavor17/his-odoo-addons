# Academic HR (RH_ACAD TO-BE): teachers from CV to attestation

Date: 2026-12-11. Owner: Director of Digital Transformation. Status: approved by the Director
(2026-12-11, "go with the recommendations").

Sources of truth:
- The six drawio files `RH_ACAD_TOBE_00..05` (v2, 2026-12-07), kept outside the
  repo in `HR Processes/Wave 3 HR academic/RH_ACAD_TOBE_v2/`.
- The Phase 1 audit (2026-12-10) and the decisions taken with the Director on
  2026-12-10 and 2026-12-11 (section 5).
- Three working spreadsheets, read for context only (personal data inside, never
  copied into the repo): the Campus+ "FLP Financial DashBoard - Teachers COHORT 02"
  Google Sheet, `FACULTY AFFAIRS 26-27.ods` and `REGISTRAR 26-27.ods`.

## 1. Why

Academic HR (the Faculty Affairs unit) runs the whole teacher cycle from Google
Sheets, Google Forms and Word documents: a CV pool of about 2,800 rows, a sheet per
semester of who teaches what, interview grids, a teacher pay sheet, a badge list,
contracts made by mail merge, attendance kept by the Registrar day by day, and
Campus+ keeping its own sheet for Flipped and Digital courses. The same teacher data
is typed four or five times, nobody can see where a file stands, and pay is
recomputed by hand in three places.

The TO-BE (drawio 00) turns 11 AS-IS processes and 32 tasks into 5 processes with
one principle: **one entry**. The teaching sheet (fiche technique) entered once feeds
the teacher file, the contract, the pay and the attestations. Odoo becomes the place
where contracts and payments are decided; the outside sheets keep feeding it and
receive back only what Odoo decides.

## 2. Goals, non-goals, anti-goals

Goals
- The five drawio processes, **state for state**: every drawio step that changes the
  status of a record is one Odoo state, named in French as in the drawio (English
  source string + `fr.po` + `ar.po`, as in every HR module).
- **Every validation, rejection and hold is traced**: user, date and time, decision,
  reason (required for a rejection or a hold).
- **All teaching modes**: Classroom, Enhanced, Live, Flipped, Digital.
- **Roles by job position** (`his.role` on `hr.job`), never named people.
- **Pay computed by Odoo** from the HIS grids (section 10); Academic HR checks only the
  gaps.
- **Contracts, amendments and attestations generated** from LibreOffice templates that
  Academic HR edits, as Word and PDF.
- **n8n brings outside data in and writes back the three FLP columns Odoo owns**
  (contract type, payment status of annex 01 and annex 02), idempotently, with retries
  and an error alert.
- **Teachers apply online and follow their file in Odoo**: an Online Jobs page with an
  academic application form, and a teacher portal (teaching sheets, contracts, payment
  status, attestations, document upload, renewal survey).

Non-goals
- Campus+'s own recruitment, scoring and filming programme: Campus+ is a separate
  entity; only its FLP sheet is a source.
- Students, exams, timetables, rooms, the LMS: the Registrar file holds them; we read
  only the academic catalogue and the teacher attendance.
- The staff recruitment channel: its public API for the main website stays as it is;
  publishing staff posts on `/jobs` too is a separate decision.
- Electronic signature: signatures stay physical (drawio 00).
- Paying teachers: Finance pays; Odoo records the payment status.
- Importing the legacy CV rows without consent (Law 18-07).
- Document generation for designations (module lead, specialty head, scientific
  council, HR-07/08/09): their flat fees are paid (section 10), the letters come later.

Anti-goals (failure even if it works)
- n8n or anyone writing to the FLP sheet outside the three owned columns.
- A sheet row, form answer or attendance row applied twice (duplicate teacher,
  contract or pay line) because n8n retried.
- Teachers (vacataires) appearing in the monthly PC Paie pay sheet, the time clock
  anomalies or the staff recruitment pipeline.
- Breaking the staff recruitment of `his_hr_recruitment` (Wave 1).
- A rule hidden in an n8n node: every business rule lives in Odoo and is tested.
- A secret (API key, Google key) in the repo, a log, a chatter message or a workflow
  export.

## 3. Constraints

- Odoo 19 Community, official image pinned by digest; no core edits; custom code in
  this repo; CI must stay green (lint, fr language test, 400-test floor).
- New modules go into `MODULES` in `ci.yml`. Tours do not run in CI.
- Staging (`miniodoo`) is a dev area; prod is not touched by this work.
- **Nothing is written to the Google Sheets except the three owned FLP columns.**
  Campus+ added a `HIS_ID` column (`C02-001`..) to the FLP sheet on 2026-12-10; it is
  the row key. Cohort 03 continues with `C03-001`.
- Google access: a Google Cloud service account, **Editor** on the FLP sheet
  (shared 2026-12-10). It must also be shared (Viewer) on the Registrar sheet and the
  two form-response sheets before their imports run.
- Templates for `report_py3o` must be **ODT with LibreOffice user fields**
  (`py3o.<expr>`); a .docx template carries no fields. Output can be .docx and .pdf.
  Template upload runs unsandboxed Python: restricted to a trusted technical group.
- Law 18-07: CV retention rules of `his_hr_recruitment` apply; remarks on teachers are
  restricted; legacy CVs without consent stay out; the application form and the portal
  carry a consent line.
- Online Jobs needs the `website` app: a public site on the Odoo domain
  (`/jobs`), linked from his.edu.dz, in the HIS look, with spam protection (core
  `google_recaptcha`). Website tours do not run in CI; the pages are checked by
  rendering them.

## 4. Approaches

Code layout
- **A. Existing layers (chosen).** `his_academic_base` gets the academic catalogue;
  a new `his_hr_academic` carries the five processes and extends `hr.applicant` for the
  academic recruitment track, reusing the mechanisms of `his_hr_recruitment`
  (interview slots, grids, reminders, refusal, CV retention, identity match). One PR
  per process still works: each adds its part in order.
- B. One module per process: each depends on the previous one anyway; five installs
  and five CI entries for no gain. Rejected.
- C. One module that also rebuilds recruitment: duplicates the staff pipeline (D4).
  Rejected.

n8n and Odoo
- **X. n8n is plumbing (chosen).** n8n posts raw rows to one Odoo import method; Odoo
  validates, applies and logs each row, keyed on a stable ID with a content hash, so a
  retry changes nothing. Odoo queues the values to write back; n8n reads the queue,
  writes the cells and acknowledges.
- Y. n8n maps fields and writes business records directly: rules in untested
  JavaScript, a wide-rights integration account. Rejected.

## 5. Decisions taken (Director, 2026-12-10 and 2026-12-11)

| # | Decision |
|---|---|
| D1 | Campus+ is a separate entity: uninstall `campus_teacher_management` and `campus_identity_bridge`. Recruitment data now in Odoo is worthless: **no backup, no export**. |
| D2 | Uninstall `insite_recruitment` (no data). |
| D3 | The FLP sheet is read by n8n on its live tab, keyed on `HIS_ID`. Odoo owns contracts and payments and writes back the contract column and both payment-status columns. Pay is the module's domain rate, not the grade (green MCA row of the grid). |
| D4 | Academic recruitment reuses the staff recruitment mechanisms (Wave 1 "staff only" rule lifted for this track). |
| D5 | Teachers are employees with a new contract type **"Vacataire"**. |
| D6 | The academic catalogue is imported from the Registrar sheet each semester. |
| D7 | n8n: outside data in, FLP write-back out, error alert. Notifications, transmission to Finance, attestations and archiving stay in Odoo. |
| D8 | Programme heads see all teachers. |
| D9 | Documents from LibreOffice templates through OCA `report_py3o`. |
| Q2 | Annex 02 (in-class part of a Flipped course) is an amendment created in Odoo; its hours come from the Registrar attendance. |
| Q5 | Law (DSP) Flipped/Digital modules use the LAW-EDU rate. |
| Q6 | Import the CV pool: rows with consent plus active teachers only. |
| Q7 | The Registrar keeps its course-tracking sheet for the first semester; n8n imports it; attendance entry moves into Odoo afterwards. |
| Q8 | The 9-digit faculty number stays as a secondary ID next to the HIS matricule. |
| Q9 | All teaching modes are in scope. |
| Roles | RH académique = Faculty Affairs; Responsable pédagogique = Registrar + department heads; Directeur pédagogique = Academic Affairs director; Resp. qualité / PFE = QA; Resp. Campus+ = Campus+ team. **Shortlist validator = Responsable pédagogique.** |
| Badge | IT disables badge and access at the end of collaboration (drawio 04 Δ6): kept. |
| Go-live | Spring 2027 is the first semester run fully in Odoo. Work under way (Fall 2026 teachers and contracts, Cohort 02 FLP rows) is loaded once as history in its final states and never written back unless changed in Odoo afterwards. |
| Kinds | One main contract per teacher and semester: HR-04 if any in-presence line, else HR-05; every later addition, every Flipped course of a classroom teacher and every annex 02 is an HR-06 amendment (the Campus+ amendment template cites the original teaching contract). |
| Exclusions | Vacataires are left out of leave accrual, the monthly pay sheet, time anomalies, QVP, training needs, staff meal entitlements, Metabase headcounts, and the personnel register until the lawyer says vacation contracts belong in it. |
| Speakers | The speakers list (4.1) is entered in Odoo by Faculty Affairs as a teaching sheet; contract kind HR-06. |
| Annex 02 | Rate = the PROF row (4,450 / 5,050 / 5,450), as the FLP sheet does. |
| Online Jobs | `website_hr_recruitment` publishes academic calls on `/jobs`; a small custom academic application page collects ranked modules from the catalogue, availability, languages and consent. Replaces the Google hiring form. |
| Portal | Teachers are portal users (free): teaching sheets, contracts, payment status, attestations, document upload, renewal survey. Replaces emailed links and the Google renewal form. |

## 6. Actors, groups and roles

New groups in `his_hr_academic` under one privilege "Academic HR" (pattern of
`docs/rbac.md`), each tied to a new `his.role` in `his_role_catalogue`, attached to
posts by the access administrator (the posts are not created by this work):

| Group | Role (post) | Can |
|---|---|---|
| `group_acad_hr` | Faculty Affairs (RH académique) | everything in the processes except signing; record CVs, shortlist, schedule interviews, check files and gaps, send to Finance, archive, attestations |
| `group_acad_pedagogy` | Registrar, department heads (Responsable pédagogique) | needs, shortlist validation, interview decision, teaching sheets, attendance entry, renewal decision, module assignment; reads and acts on all teachers, every faculty (D8; builder's call: no write limit by faculty) |
| `group_acad_director` | Academic Affairs director (Directeur pédagogique) | signs contract and attestation batches |
| `group_acad_quality` | QA (Resp. qualité / PFE) | remarks, supervision and jury missions |
| `group_acad_campus` | Campus+ team | confirms Flipped/Digital production milestones |
| existing IT group (`his_hr_dossier.group_hr_it`) | IT | badge tasks |
| existing Finance group (the one that pays in `his_purchase_finance`; builder picks the exact one) | Finance | marks pay lines paid |
| `group_acad_integration` | service account `svc_n8n_academic` (its own service role `role_n8n_academic`; the shared `role_n8n_service` of the admissions account is not reused, least privilege) | calls the import and write-back methods only |

Teachers are **portal users** (no internal licence, no backend access): created when
their file is opened, invited by email, they see only their own records.

## 7. Data model

### 7.1 Academic catalogue (`his_academic_base`)

- Department = existing `his.faculty` (codes DSP, MI, SHS, ST, SEGC, EDU).
- `his.academic.semester`: academic year (`2026-2027`), season (fall/spring), start,
  end, renewal-form deadline, assignment status (computed: ready when no uncovered
  module).
- `his.academic.specialty`: code (INF, SI, SSI, CYB, WEB, ECO, ECOM, FIN, EGE, MBA,
  COM, GES, SOC, PSY, LAW, PUBL, BUSL, EDU…), name, faculty, optional parent (filière).
- `his.academic.group`: name (`L1-MI-G1-FR`), level (L1..M2), faculty, specialty,
  language, semester.
- `his.academic.module`: code (`MIN211N`), title, faculty, specialty, level, semester
  number, unit type (UEF/UEM/UED/UET), weekly lecture/TD/TP hours, weeks, coefficient,
  credits, language, rate domain (S.B / INFO / ECO / LAW-EDU, used by Flipped pay).
  Several codes in one sheet cell become several modules.
- Teaching mode selection: classroom, enhanced, live, flipped, digital.
- On `his.person`: `his_faculty_number` (9 digits, unique, optional: recruitment year,
  birth year, grade code, department code, serial) and ranks VAC, PhD, Professional
  added to `rang_academique`.

### 7.2 Processes (`his_hr_academic`)

- `hr.applicant` (academic track): `his_acad_state`, wished modules (ranked), faculty,
  specialty, availability per weekday and period, languages, consent, form reference;
  link to the need.
- `his.acad.need`: semester, faculty, specialty, modules, skills, qualifications,
  requester, shortlisted applicants, state.
- `his.acad.sheet` (teaching sheet, the central record): teacher (person, then
  employee), semester, source (classroom recruitment / FLP row / renewal), state.
  Lines `his.acad.sheet.line`: module, group, mode, weekly lecture/TD/TP hours, weeks,
  planned hours, days and periods, hourly rate, planned amount, FLP `HIS_ID` when it
  comes from the FLP sheet, annex (01 content / 02 in-class) for Flipped.
- `his.acad.contract`: teacher, semester, kind (teaching contract HR-04, Campus+
  contract HR-05, amendment HR-06 with annex 01/02), sheet lines covered, generated
  files, three-copy record, handover acknowledgement, state.
- Teacher file on `hr.employee`: documents through `his.hr.document` (new document
  types for vacataires), badge status (none, requested, ready, handed, disabled),
  archive box location. **A salaried staff member may also teach** (builder's call
  from the review): the teaching engagement lives on `his.acad.sheet` and
  `his.acad.contract`, never on the employee's version. A person with no employee
  record gets one with a Vacataire version; an existing employee keeps their version
  and contract type. Vacataire versions have `his_on_pay_sheet` and
  `his_time_tracked` off, and a computed `his_is_vacataire` on the employee lets the
  other staff processes leave them out (section 13, question 3).
- `his.acad.batch`: kind (contracts / attestations), sent to the director on, returned
  on, items, state.
- `his.acad.pay.run`: semester (or mission period), lines per teacher and sheet line:
  planned hours, hours done, extra, deducted, rate, amount, gap flag and reason,
  payment status (not started / ongoing / paid); mission lines; flat-fee lines.
- `his.acad.mission`: teacher, kind (internship report, PFE, licence dissertation,
  master dissertation, "1275" licence, "1275" master), role (supervisor, jury
  president, examiner), domain, count, confirmed by QA.
- `his.acad.remark`: teacher, date, author, text (HR and QA only).
- `his.acad.renewal`: teacher, semester, form reference, answers (continue, wished
  modules, availability), decision and reason, state.
- `his.acad.attestation`: teacher, academic year, content snapshot, files, state.
- `his.acad.step` (decision log, shape of `his.purchase.step`): record (model + id),
  step, user, date-time, decision (done / approved / rejected / on hold / released),
  reason; a mixin adds a read-only "Decisions" tab to every process record.
- `his.acad.import`: source, external key, payload (JSON), payload hash, state
  (received / applied / needs review / error), message, target record, batch.
- `his.acad.writeback`: sheet, row key (`HIS_ID`), column (contract / payment annex 01
  / payment annex 02), value, state (pending / done / error), attempts, last error.
- `his.acad.rate`: rate tables (section 10), seeded, editable by Faculty Affairs.

## 8. The five processes, state for state

States below are the record's `state` selection; the French label is the translation.
Every transition button writes a `his.acad.step` line.

### 8.1 Process 01, recruitment (applicant `his_acad_state`, need `state`)

| Ref | Actor | Transition | State (FR) |
|---|---|---|---|
| 1.1 | Faculty Affairs / candidate | CV recorded: applied on `/jobs`, or sent to the mail alias of the academic job, or brought on paper and typed in | `cv_registered` CV enregistré |
| 1.2 | Odoo | on creation: email with a personal link to the academic application page (skipped when the candidate already filled it on `/jobs`) | `form_sent` Formulaire envoyé |
| 1.3 | Odoo | application page submitted (ranked modules, availability, languages, consent), identity matched (`_find_or_flag_match`), duplicates merged | `in_pool` Dans la base des CV |
| 1.4 | Programme head | need entered then submitted | need `draft` Brouillon → `submitted` Soumise |
| 1.4 | Odoo | pool filtered on the need's modules, faculty and specialty (a search action) | — |
| 1.4 | Faculty Affairs | applicants shortlisted on the need, list proposed | applicant `shortlisted` Présélectionné; need `proposed` Liste proposée |
| 1.4 | Programme head | list validated, or refused with a reason (back to `submitted`) | need `validated` Liste validée / `refused` Liste refusée |
| 1.5 | Faculty Affairs | after the phone call, books an interview slot for the candidate (`his.hr.interview.slot`); invitation, day-before reminder, programme head informed | `interview_scheduled` Entretien planifié |
| 1.6 | Programme head + Faculty Affairs | interview on the common grid (survey: teaching style, behaviour, class management, expertise, result, remark; micro-teaching), decision with reason | `validated` Validé / `not_validated` Non validé |
| 1.7 | Programme head | completes the teaching sheet pre-filled from the need | sheet `draft` À compléter |
| 1.7 | Odoo | sheet sent to the teacher (PDF), Faculty Affairs informed | sheet `sent` Transmise; applicant `sheet_sent` Fiche transmise |

A refused applicant gets the reasoned refusal and the pool-consent question of the
staff track (Law 18-07). The need is `covered` Couvert when every module has a
validated teacher, `cancelled` Annulé otherwise.

### 8.2 Process 02, contract and file (`his.acad.contract`)

Entry points: a sent teaching sheet (classroom), an FLP row with an assigned teacher
(Flipped/Digital, 3.1), a speakers list (4.1: external speakers paid by mission,
entered by Faculty Affairs as a teaching sheet; see section 13, question 4), a
renewal with modules assigned (04).

Contract kind (section 13, question 2): one main contract per teacher and semester,
HR-04 if the teacher has any in-presence line, otherwise HR-05 (Flipped/Digital
only); every course added after the main contract, every Flipped course of a
classroom teacher and every annex 02 is an HR-06 amendment. A teacher without an employee record gets one (person type `enseignant`,
version with contract type Vacataire, dates = semester).

| Ref | Actor | Transition | State (FR) |
|---|---|---|---|
| 2.1 | Odoo | contract created from the sheet lines | `created` Dossier créé |
| 2.1 | Faculty Affairs | admin data checked and completed | `checked` Informations vérifiées |
| 2.2 | Odoo | contract or amendment generated from the template (.docx + .pdf, named teacher-kind-semester) | `generated` Contrat généré |
| 2.3 | Odoo | sent with internal documents and the list of required pieces (mail tracked) | `sent` Contrat envoyé |
| 2.4/2.9 | Teacher / Odoo | pieces uploaded in the teacher portal, each checked; reminders (`his.hr.deadline`); dashboard complete / incomplete | `documents` Pièces en cours → `complete` Dossier complet (skipped at once when the file is already complete from an earlier semester) |
| 2.5-2.6 | IT | photo accepted → badge task to IT; badge `requested` → `ready` | (badge status on the employee) |
| 2.7 | Faculty Affairs | teacher called in: deposit, signature | `convened` Convoqué |
| 2.8 | Faculty Affairs | badge handed, identity checked | badge `handed` |
| 2.10 | Pedagogical director | contracts signed in a batch (sent / returned dates) | `signing` En signature → `signed` Signé |
| 2.11 | Faculty Affairs | three copies recorded (Ministry, teacher, file) | `copies` Exemplaires répartis |
| 2.12 | Odoo | "signed contract available" email | `notified` Enseignant notifié |
| 2.13 | Faculty Affairs | contract handed, date and paper receipt (`his.hr.acknowledgement`, paper mode) | `handed` Contrat remis |

When a contract covering an FLP row reaches `generated`, its kind is queued for write
back to the FLP contract column (sheet values: عقد التدريس / عقد التدريس بمنهجية الصف
المعكوس / ملحق عقد التدريس).

### 8.3 Process 03, service done and pay (`his.acad.pay.run`)

| Ref | Actor | Transition | State (FR) |
|---|---|---|---|
| — | Odoo | run opened at the end of the semester or of the missions | `collecting` Saisie en cours |
| 6.1 | Programme head / import | attendance per line (first semester: imported from the Registrar sheet) confirmed | (line) |
| 7.1 | Campus+ team / import | Flipped/Digital milestones (videos, questions, quizzes, completion) from the FLP sheet, confirmed | (line) |
| 8.1 | QA | missions confirmed | (line) |
| 6.1 | Odoo | all three entries confirmed → hours due, extra, deducted computed | `computed` Heures calculées |
| 6.1/7.1/8.1 | Faculty Affairs | only flagged lines checked; unjustified gap returned to whoever entered it | `gaps` Écarts à vérifier → `correction` Correction demandée / `justified` Écarts justifiés |
| 6.2/7.2/8.1 | Odoo | pay table generated (pdf + xlsx) | `table` Tableau généré |
| 6.2/7.2 | Odoo | cheque, ID and Moustachir agreement attached from the teacher file | `attached` Pièces jointes |
| Δ6 | Faculty Affairs | payment files sent to Finance, dated (Finance task) | `sent_finance` Transmis aux Finances |

Finance then sets each line's payment status (ongoing, paid). A change on a line that
comes from an FLP row queues the payment-status write back (annex 01 → column AO,
annex 02 → column BA; values لم تبدأ / متواصلة / تم الدفع).

### 8.4 Process 04, end of semester (`his.acad.renewal`, `his.acad.remark`)

| Ref | Actor | Transition | State (FR) |
|---|---|---|---|
| 9.1 | QA (+ Faculty Affairs) | remark recorded (date, author), history per teacher | (no state) |
| 10.1 | Odoo | renewal survey opened in the teacher portal (continue, modules, availability), email with the deadline, reminder | `form_sent` Formulaire envoyé |
| 10.1 | Teacher | survey answered in the portal | `answered` Réponse reçue |
| 10.2/11.1 | Programme head | continue or not, with reason (answers + remark history shown) | `continue` Poursuite décidée / `ended` Fin de collaboration |
| 10.2 | Programme head | modules assigned → next semester's draft teaching sheet | `assigned` Modules affectés |
| 10.2 | Odoo | assignment table; uncovered modules become a draft need (01); semester "assignments ready" when none | — |
| 11.1 | Faculty Affairs | file and contracts collected | `collected` Dossier récupéré |
| Δ6 | IT | badge and access disabled (task; badge `disabled`) | (parallel) |
| 11.1 | Faculty Affairs | all checked, archived, box location recorded (waits for the IT task) | `archived` Archivé |

Decision emails follow the Faculty Affairs procedure: confirmation, end of contract,
conditional continuation.

### 8.5 Process 05, attestations (`his.acad.attestation`)

| Ref | Actor | Transition | State (FR) |
|---|---|---|---|
| 5.1 | Faculty Affairs / Odoo | generated from sheet lines and missions of the year | `generated` Générée |
| 5.1 | Faculty Affairs | checked; if incomplete, missions added and regenerated | `to_complete` Encadrements à compléter / `checked` Vérifiée |
| 5.1 | Pedagogical director | signed in a batch | `signing` En signature → `signed` Signée |
| 5.1 | Faculty Affairs | handed, copy kept in the file (`his.hr.document`) | `handed` Remise |

## 9. Decision log

`his.acad.step` copies the shape and rules of `his.purchase.step`: written in sudo,
user taken from the session, fields read-only, kept when the record is deleted
(`ondelete` set null on the link). Rejections, refusals, corrections and holds open a
reason dialog; the reason is required. No separation-of-duties pairs in this first
version (not asked).

## 10. Pay rules (seeded in `his.acad.rate`, editable by Faculty Affairs)

- **Classroom / Enhanced / Live (in-presence):** hourly rate = base 2,500 DA +
  supplement by grade × department:

  | Grade | MI | SEGC | SHS | DSP | ST |
  |---|---|---|---|---|---|
  | PROF | 1,700 | 1,300 | 700 | 700 | 1,300 |
  | MCA | 1,100 | 1,100 | 500 | 500 | 1,100 |
  | MCB | 900 | 800 | 300 | 300 | 800 |
  | MAA | 700 | 500 | 300 | 300 | 500 |
  | VAC, PhD, Professional | 500 | 0 | 0 | 0 | 0 |

  EDU follows SHS (builder's call; confirm with Faculty Affairs). **The department is
  the teacher's own department** (as in the "HR ACADEMIC" tab: one department and one
  rate per teacher), stored on the teacher for the semester and copied to each line,
  where Faculty Affairs can override it (builder's call).
- **Flipped / Digital content (annex 01):** same rate for every grade, by the
  module's rate domain: S.B 3,750; INFO 4,850; ECO 4,850; LAW-EDU 4,250 DA/h
  (MI → INFO, SEGC → ECO, SHS, DSP and EDU → LAW-EDU, ST → S.B). Content fees = rate ×
  Flipped hours (weeks × weekly lecture hours); follow-up = 30 % of the content fees;
  annex 01 total = both.
- **Flipped in-class part (annex 02):** rate × in-class session hours from the
  attendance. Rate: see section 13, question 1.
- **Flat fees:** specialty head 120,000 DA per year; module lead 8,000 DA per
  semester (lines added by Faculty Affairs).
- **Missions:** supervision fees by kind and domain hours (internship report 1,000;
  PFE 1,200; licence dissertation 1,200; "1275" licence 1,500; master dissertation
  1,500; "1275" master 1,700, with 12/10/8 or 15/15/15 hours for MI-ST / ECO / SHS-DSP),
  jury examiner 2,300 (licence) or 2,500 (master). Exact formula: builder confirms
  with Faculty Affairs on the pay PR.
- **Hours done:** planned hours × sessions done ÷ sessions planned; make-up sessions
  count as done, missed sessions are deducted; "-3H" style entries deduct the hours
  written. Mapping of the Registrar day codes (`M ✓`, `A ✓`, `X`, `recup`, `Buffer`,
  `-3H`, percentages) confirmed with the Registrar on the pay PR.

## 11. Documents

- OCA `report_py3o` vendored (19.0, with `VENDOR.md`); the Dockerfile adds
  `libreoffice-writer-nogui`, the fonts HR uses (metric clones) and `py3o.template` /
  `py3o.formats`. Verified on 19.0 on 2026-12-06 (Arabic, loops, 0.8 s per PDF).
- One report per document: teaching sheet (HR-03), teaching contract (HR-04), Campus+
  contract (HR-05), amendment (HR-06, annex 01 / annex 02), attestation, pay table.
  Each ships a default .odt made from Faculty Affairs' current documents. HR-05 and
  HR-06 already exist as Word files in `HR Processes/Docs/` (the Flipped fixed-term
  contract and its amendment); the others are delivered when their PR needs them.
- Fields of those two templates: teacher name, academic rank, home university,
  specialty, semester and academic year, module(s), fees table (module, total,
  payment terms), original contract date (amendment), signing date. The institution
  block (name, address, accreditation number and date) comes from the company (three
  companies: HIS, IRA, HTC), with new company fields for the accreditation; the
  signatory is the holder of the Academic Affairs director post; the Moustachir
  paragraph (agreement SR0005/2025, pays on HIS's behalf) stays as fixed text.
- A "Document templates" screen for Faculty Affairs: download the current template,
  upload a new one, reset to default, who and when. Upload itself is restricted to a
  trusted technical group (unsandboxed Python).
- Output: .docx and .pdf, named `<kind>_<teacher>_<semester>`, attached to the record.

## 12. Integrations

### 12.1 Odoo side

- `his.acad.import.submit(source, rows)`: public method (JSON-2 refuses `_` methods),
  allowed to `group_acad_integration` only. Per row: key + payload hash; same key and
  hash = nothing; same key, new hash = re-apply; failures stored with a message and
  shown to Faculty Affairs; a row that needs a human (unknown teacher name, ambiguous
  identity) goes to `needs review`, and the human's choice is remembered for that key.
- `his.acad.writeback.pending(limit)` and `his.acad.writeback.confirm(ids, errors)`:
  same group. A newer value for the same cell supersedes a pending one.

### 12.2 Sources

| Source | Key | Lands in | Schedule |
|---|---|---|---|
| FLP sheet, live tab | `HIS_ID` | sheet lines (Flipped/Digital), teacher assignment, milestones (videos, questions, quizzes, completion, confirmed) | every 15 min |
| Registrar sheet: catalogue (Teachers Final Affiliation) | module code + group | `his.academic.*` | on demand, each semester |
| Registrar sheet: course tracking | method + group + module + teacher | attendance per sheet line | daily (first semester) |
| CV pool (one-off, Faculty Affairs "DATA BASE CVs") | email | applicants `in_pool` with consent, and active teachers | once |

Applications and renewals no longer come from Google Forms: they are entered by the
teachers in Odoo (Online Jobs page and portal).

### 12.3 n8n side

- Instance `n8n.his.edu.dz`. Workflows created through the n8n API with the key the
  Director provides when the PR needs it; JSON exported to `deploy/n8n/` with
  credential names only.
- Credentials: the Google service account (Sheets API), and an Odoo API key of
  `svc_n8n_academic` (Bearer on `/json/2`). Never in the repo.
- Workflows: W1 FLP read, W1b FLP write-back, W2 Registrar catalogue, W3 Registrar
  attendance, W6 CV pool (one-off, manual trigger), W0 error alert. Each: HTTP retries with
  backoff (3 tries), batches of 50 rows, n8n error workflow = W0, which emails Faculty
  Affairs and the admin with the workflow, the row key and the message.
- The old inactive workflows (Campus+ API, probes) are deleted with the Director's
  key; `Admission Workflow` is not touched.

## 13. Review questions

The five questions raised by the builder check (go-live, contract kinds, exclusions,
speakers, annex 02 rate) were answered by the Director on 2026-12-11; the answers are
in section 5. Everything marked "builder's call" or "confirm on the PR" is settled at
that PR with Faculty Affairs or the Registrar without changing the design.

## 14. Removal of Campus+ and InSite

- Repo: delete `campus_teacher_management`, `campus_identity_bridge`,
  `insite_recruitment`; remove them from `MODULES`; drop `_check_not_campus` in
  `his_hr_recruitment` and the README lines about Campus+; check that no other module
  depends on them (`his_pos_partner_scope`, his_meal_management references).
- Staging (Director's OK first): uninstall the three modules; delete the applicants
  of the "Campus+ Teacher" job and the job (worthless, D1). Prod has none.
- Decision record `docs/decisions/2026-12-11-academic-hr-scope.md`.

## 15. Verification

- Tests per state transition (allowed and refused) and per role with `with_user`
  (Faculty Affairs, programme head, director, QA, Campus+, IT, Finance, integration,
  a plain employee who sees nothing).
- Import: same row twice = one record; changed row = update; unknown teacher =
  `needs review`; a row from another source cannot touch the FLP cells.
- Write-back: only the three columns; newest value wins; confirm and error paths.
- Pay: worked examples from the sheets (in-presence by grade × department, Flipped by
  domain, 30 % follow-up, annex 02, missions, flat fees).
- Vacataires excluded from the monthly pay sheet and time anomalies.
- fr + ar translations complete (CI language test); staging check per role in French
  and Arabic after each install; templates rendered and looked at (Arabic).

## 16. Delivery (one PR each, in order)

1. Remove Campus+ and InSite (+ decision record).
2. Foundation: catalogue in `his_academic_base`; `his_hr_academic` with groups and
   roles, decision log, import and write-back models and methods, rate tables, the
   Vacataire contract type and teacher document types, integration account; W0.
3. Documents: vendor `report_py3o`, Dockerfile, template screen.
4. Process 01 (+ Online Jobs and the academic application page, W6 one-off CV pool).
5. Process 02 (+ teacher portal: sheets, contracts, uploads; W1/W1b FLP read and
   contract write-back).
6. Process 03 (+ W3 attendance, milestones, payment write-back, payment status in the
   portal).
7. Process 04 (+ renewal survey in the portal, W2 catalogue).
8. Process 05.
9. Go-live load: Fall 2026 teachers, contracts and Cohort 02 FLP rows loaded as
   history in their final states, excluded from write-back (section 13, question 1).

Each PR updates `docs/HANDOFF.md`, adds tests, keeps CI green, and is installed on
staging only after the Director's OK.
