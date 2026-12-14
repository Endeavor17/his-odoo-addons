# Academic HR: the real HIS templates (HR-04, HR-07, letterhead, pieces, pro rata)

Date: 2026-12-14. Module: `his_hr_academic`. Follows PR 8 (process 05, #131).

## Why

Faculty Affairs delivered the documents HIS really uses (in `~/HR Processes/Docs`, given
2026-12-14). Odoo prints example templates we wrote. Until they match the real papers, nothing
Odoo prints can be signed. One document also changes a process: the real attestation is
issued **on request** and covers **teaching only**.

## Decided by the user (2026-12-14)

- Supervision and jury missions stay **off** the attestation.
- Attestations are issued **on request**, not for every teacher at the end of the year.
- Go ahead with: the real HR-07 and HR-04, the rules sheets, the pieces list, pay pro rata,
  the HIS letterhead on the templates.

## Sources

| File | Becomes |
|---|---|
| `شهادة تدريس.docx` | HR-07 attestation (Word, with the letterhead images) |
| `عقد_التدريس.pdf` | HR-04 classroom contract (PDF only) |
| `الأحكام التنظيمية الخاصة .pdf` | page appended to HR-04 ("annex 01" of the paper contract), signed |
| `القانون  الداخلي للأستاذ.pdf` | page appended to HR-04, signed "read and approved" |
| `الملف الإداري .pdf` | the teacher pieces list ("annex 02" of the paper contract) |
| `رخصة.pdf` | the home-university authorisation form (context only in this PR) |

Out of this PR, kept for later: module-lead annex, dissertation supervision contract,
Moustachir adhesion + three-party note, full-time staff contract.

## Goals

1. **HR-07 = the real attestation.** Arabic only, HIS letterhead. "The pedagogical director of
   the Higher Institute of Sciences certifies that" teacher name, date of birth, academic rank
   "taught the following modules": table module | level | academic year; "issued at the request
   of the person concerned"; date; pedagogical director.
2. **Process 05 on request.** Faculty Affairs generate one attestation for one teacher when
   asked. No bulk generation for a year.
3. **HR-04 = the real classroom contract** + the two rules pages, HIS letterhead.
4. **Letterhead** on what leaves HIS: HR-03 teaching sheet, HR-04/05/06, HR-07. First page =
   the full header (Republic, Ministry, HIS), next pages = the seal only; footer = address,
   accreditation 1951 of 26/11/2019 (both are in the images).
5. **Pieces list = the real list.**
6. **Pay below 100 % progress = pro rata** (the contract: "may deduct an amount on a pro rata
   basis").

## Non-goals / anti-goals

- No mission rows, no "supervisions to complete" state, no hours on the attestation.
- No teacher-side "request an attestation" button in this PR (see my calls).
- Do not change the FLP "annex 01/02" fee lines: the paper contract's annex 01/02 (rules,
  admin file) are different things and get no "annex" label in Odoo.
- Never a real teacher's name in a test, fixture or rendered sample.

## Approaches considered

- **A. Rework process 05 in place (chosen).** Remove missions, the bulk mode and the render
  cron; the record becomes "one teacher, one company, every year taught". Deletion-heavy,
  keeps the signing batch, scan and handover already reviewed in PR 8.
- B. Keep process 05 and only swap the template. Rejected: the template has no hours or
  missions, so the snapshot, the "to complete" step and the yearly bulk mode would remain as
  dead work for Faculty Affairs.
- C. A new lightweight "certificate request" model. Rejected: duplicates the batch, scan and
  handover of PR 8.

## Design

### HR-07 attestation (process 05)

- **Record:** teacher + company; `academic_year` goes. Rows = every sheet line of the
  teacher's **signed** contracts at that company (`SIGNED_CONTRACT_STATES`), all years, sorted
  by semester start then module. One row per (module, level + specialty, academic year): two
  groups of the same module, level and year print once.
- **Row columns:** module name | level = "السنة N ليسانس (specialty)" or "السنة N ماستر
  (specialty)" from the group's `level` (L1..M2) and `specialty_id` | academic year of the
  semester (Latin digits kept LTR, trap of PR 8).
- **Date of birth:** a field on the attestation, filled from the employee's `birthday` at
  generation; Faculty Affairs type it while the attestation is editable. **Checked refuses an
  attestation without a date of birth.**
- **Live uniqueness:** at most one attestation per teacher + company that is not handed or
  cancelled. A handed attestation is history; the next request makes a new one.
- **Removed:** mission rows and fields (`mission_line_ids`, `kind`, `mission_kind`, `role`,
  `count`, `mission_id`), state `to_complete` and its button/reason, hours and total hours (and
  the paid-hours lookup R8-3), the bilingual labels, the "all teachers of the year" mode of the
  wizard (teacher becomes required), the render cron and `files_pending` (one attestation
  renders inside the request).
- **Past years (decided 2026-12-14):** Faculty Affairs add rows by hand for years Odoo does
  not know, as **plain text** (module, level, academic year). A hand row is either plain text
  or, as today, picked from the catalogue; the template prints the text when present.
- **Kept:** generated → checked → signing batch → signed → scan → handed (file copy, portal,
  mail), hand-added rows while editable, regenerate, cancel, access rules, `group_ids` on the
  report.
- **Migration:** delete mission rows, `to_complete` → `generated`, drop the cron. Staging only
  (no prod data; smokes were rolled back).

### HR-04 classroom contract

- Rebuilt as `.odt` from the PDF text, same structure: parties (institution block from the
  company fields already used by HR-05/06), article 1 (semester, year, modules, weekly hours
  total / lecture / TD / TP, total semester hours), 2-9 as written, Moustachir paragraph,
  payment dates (S1: 3 weeks after exams; S2: 3 weeks after deliberations), signatures with
  "read and approved" and fingerprint box.
- Appended pages: the regulatory provisions (absences, sanctions) and the teacher internal
  rules, each with the teacher's name and a signature block.
- **The PDF's Arabic extracts garbled** (lam-alef, doubled alef). The text is retyped and must
  be proofread by a native speaker before the template is used; the Word originals, if they
  exist, replace the retyping.

### Letterhead

- The two JPEGs from the attestation `.docx` become the page background of the templates'
  page styles (first page / following pages). Body margins leave the header and footer areas
  free.
- **Limit:** the shipped templates carry the **HIS** letterhead for every company. IRA and HTC
  are fictitious on staging today; when they become real they need their own templates
  (uploadable from the template screen).

### Pieces

- Asked list (vacataires): photo, ID card, crossed cheque (rename of "bank details"), social
  security card (**new**), home-university authorisation (rename of "employer authorisation"),
  latest rank decision (**new**), last diploma (rename of "diplomas"). The CV is **no longer
  asked** (it comes with the application): archived, existing CV documents stay.
- **Renewed each academic year:** the home-university authorisation and the latest rank
  decision. A new flag on the document type (`his_acad_yearly`): such a piece counts only when
  accepted on or after the first day of the contract's academic year (first semester start of
  that year). Those types become `multiple` so a new year adds a new document.
- A new bank account ("new cheque if the account changed") stays a manual request by Faculty
  Affairs.

### Pay

- Default of "Progress below 100 %" becomes **pro rata**; the migration sets existing companies
  to pro rata.

## Builder's calls (mine, to check)

1. The attestation covers **all years** at HIS (the real table has a year column).
2. "On request" = Faculty Affairs generate for the teacher who asked (phone, email, desk). A
   portal "request" button is a later option.
3. Missing date of birth blocks Checked (blank on a signed paper is worse than a delay).
4. Letterhead on outgoing papers only; the pay table to Finance stays plain.
5. HR-04 only gets the rules pages; HR-05/06 (Flipped) unchanged except the letterhead.
6. **What counts as taught:** lines of signed contracts whose semester has **ended** (a request
   in October does not list the running semester). Every mode counts, Flipped and Digital
   included (the teacher taught that module online); a Flipped content line and its annex 02
   line of the same module, level and year print once.
7. **Signatory:** the pedagogical director = the holder of the Academic Affairs director post
   (role mapping decided 2026-12-11); unchanged.
8. **Arabic data:** module and specialty names print as stored (many modules are taught and
   named in French). Checked also refuses an attestation whose teacher has no Arabic name
   (`nom_arabe`), like the date of birth; Faculty Affairs ask HR to fill it.
9. **Yearly pieces:** a yearly piece counts when accepted on or after **1 June** of the
   academic year's first calendar year (1 June 2026 for 2026-2027: calls in July, contracts by
   30 July). Sending a contract adds a fresh request for every yearly piece not yet valid for
   that year (the types are `multiple`); the reminder cron also re-checks completeness.

## Still open (not blocking this PR)

- Absence cost with pro rata: an absence lowers progress **and** deducts 1.5 h (counted twice).
  The rules sheet's sanction for absences is "fewer modules next semester", not money: HR to
  say whether the 1.5 h deduction should be 0.
- Word originals of the PDFs; native-speaker proofreading of HR-04.
- The HIS–Moustachir agreement (SR0005/2025): the delivered file is the teacher adhesion form.

## Done when

- HR-07 and HR-04 render in staging-like data, looked at as images (fr and ar users), with the
  letterhead; the CI replay is green with no `odoo.schema` error; fr/ar translations complete;
  HANDOFF updated; one independent review fixed.
