# HR administrative documents: editable templates and three missing processes

Date: 2026-12-21. Owner: Digital Transformation Director. Builder: Claude (lead engineer).

## 1. Intent

HR gave us its real staff forms on 2026-12-10 (`~/HR Processes/Docs/DOCUMENTS_RH_HIS.pdf`, `_HTC.pdf`, `_IRA.pdf`:
the same 10 forms on each company's letterhead) and the standard staff contract on 2026-12-14
(`contrat de travail type.docx`, Arabic). Nothing used them: the staff PDFs Odoo prints today are QWeb drafts written
by Claude in HR Waves 1-2, never reviewed by HR, on Odoo's generic layout, and not editable by HR.

The Director asked (2026-12-21):
- make the PDFs editable: HR changes its wording from Odoo (template screen + in-browser editor, as for the academic
  documents HR-03..HR-07);
- build the processes behind the forms that Odoo lacks, drawn first as TO-BE diagrams in the Director's own style.

Success: every one of the 11 documents prints from the record it belongs to, on the right company's letterhead, with a
register number, filled from Odoo data; a Template Designer can open and change any of them in the browser; the three
new processes run end to end with the right approver and leave a document in the employee's file.

## 2. The 11 documents and where they come from

| # | Document (language) | Record | When it is produced | Replaces |
|---|---|---|---|---|
| D1 | Leave request form: annual / unpaid / exceptional (ar) | `hr.leave` of those types | Button "Print the Form" (paper copy for signatures), any state | nothing (new) |
| D2 | Recovery day request (ar) | `hr.leave` of type Recovery Time Off | Button "Print the Form" | nothing (new) |
| D3 | Exit / absence permit (ar) | `hr.leave` of the new type Exit Permit (P1) | On approval, kept in the file | nothing (new) |
| D4 | Certificat de travail (fr) | `his.hr.departure` | When the departure becomes effective (today's trigger) | QWeb `report_departure_work_certificate` |
| D5 | Attestation de travail (fr) | `his.hr.work.attestation` (P3) | When HR generates it | nothing (new) |
| D6 | Mission order (ar) | `his.hr.mission` (P2) | On approval | nothing (new) |
| D7 | Annual leave exit authorisation (ar) | `hr.leave`, annual type | On validation (today's trigger) | QWeb `action_report_leave_certificate` for that type |
| D8 | Unpaid / exceptional leave exit authorisation (ar) | `hr.leave`, unpaid or exceptional type | On validation | same QWeb, for those types |
| D9 | Departure clearance, one row per department (ar) | `his.hr.departure` | Button "Print the Clearance", from registration on | nothing (new) |
| D10 | Overtime authorisation request (ar) | `his.hr.overtime.request` | Button "Print the Form", any state | nothing (new) |
| D11 | Employment contract (ar) | `his.hr.hiring` | `action_send_contract` (today's trigger) | QWeb `report_employment_contract` |

Wording, layout, boxes and signature blocks are copied from the HR files; nothing is reworded. Where a form has a
blank Odoo knows, Odoo fills it; where Odoo does not know it (a signature, "continuity of service" on D1), the box stays
empty for the pen. Leave types without a real HR form (sick, maternity, medical visit, ...) keep today's QWeb leave
certificate. The other QWeb drafts (offer letter, contract review letters, mobility amendment, resignation reply,
end-of-contract notice, settlement receipt, asset handover, registers, training and evaluation reports, first login
sheet, work accident pre-fill) are **out of scope**: HR has not given their real forms.

## 3. Engine changes

### 3.1 One template, three letterheads

`report_py3o` keeps one template per report, and the academic templates already carry the letterhead as a page
background (`Pictures/lh_first.jpg` on the first page style, `Pictures/lh_next.jpg` after). The three companies'
forms differ only by the letterhead and the identity lines (name, address, registration number, reference prefix).

So: **one template per document, the letterhead swapped at print time.** In `his_report_templates`:
- `ir.actions.report.his_company_letterhead` (Boolean, default False).
- After py3o renders the ODT and before LibreOffice converts it, when the flag is set and the printed record's
  company has letterhead images, replace `Pictures/lh_first.jpg` / `Pictures/lh_next.jpg` in the ODT with the
  company's images. No image on the company = the template's own picture is kept (today's behaviour).
- The company is the record's `company_id` (employee's company for HR records); a record without one uses the
  current company.
- The editor (Collabora draft) and "Download" show the template as stored (HIS letterhead): the swap happens only on
  print.
- The flag is also set on the academic HR-03..HR-07 reports: nothing changes until a company gets images, and IRA /
  HTC then print on their own letterhead (closes the HANDOFF item "IRA and HTC need their own templates").

### 3.2 Company identity for documents

New module **`his_hr_documents`** (depends `his_hr_leave`, `his_hr_time`, `his_hr_lifecycle`,
`his_report_templates`, `his_partner_dz`). On `res.company` (tab "HR Documents", HR Admin and system):
- `his_doc_code`: HIS / HTC / IRA (selection, required for numbering; free char is not allowed: the code is printed).
- `his_doc_legal_name` (fr, e.g. "SARL HIGHER INSTITUTE OF SCIENCES"), `his_doc_legal_name_ar`,
  `his_doc_address` (fr), `his_doc_address_ar`, `his_doc_employer_number` ("Immatriculé sous le N°").
- `his_letterhead_first`, `his_letterhead_next` (JPEG). Defaults: the shipped image set of the company's code, so a
  company only has to pick its code. Shipped images: `static/letterhead/{his,htc,ira}_{first,next}.jpg`, cut from
  the HR PDFs (header and footer bands kept, body whited out).
- Signatory: the French certificates print "Le Directeur", the Arabic forms "المدير التنفيذي"; the name under it is
  the company's Executive Director (`company._his_hr_user("director")`), left blank when nobody holds the post.
- Values from the HR forms, filled by the install hook on the main company (code HIS) only:
  HIS = "SARL HIGHER INSTITUTE OF SCIENCES", "114 Route Bordj El Bahri, Bordj El Kiffan – Alger", 16 447 822 51.
  HTC ("SARL HIS TRAINING CENTER ...", 16 468 747 39) and IRA ("SARL IRA", "Hai Abila lot 02 RDC Bordj El Kiffan",
  16 443 779 43) are written in the README for the admin; the hook never guesses which company is which.

### 3.3 Register numbers

The forms carry "Référence : N° ……/RH/HIS/2026". One register per company and year, shared by every numbered
document (D4-D9: the forms that carry a reference line; D3 and D11 have none): `N° 0001/RH/<CODE>/<YEAR>`, sequence created on demand per company (`company_id` set,
yearly date range, padding 4). The number is taken at the first print of a record and kept on reprints
(`his_doc_ref` on each record). D1, D2, D10 (request forms) are not numbered.

### 3.4 Print rights and the employee's file

- Every new report carries `group_ids` (py3o renders in sudo; `_his_check_print` falls back to "any employee" when
  empty). HR Admin for all; plus the Executive Director for D6; managers for D1/D2/D3/D10 of their team; the employee
  for their own D1/D2/D3/D5/D7/D8/D10 through the stored copy.
- The produced PDF is stored as an `his.hr.document` of an employee-visible type, so it appears in My Documents.
- `his.hr.acknowledgement._his_request` renders with `_render_qweb_pdf` today: it must call the py3o renderer when
  the report is py3o.
- Template screen: HR Files > Configuration > Document Templates (HR Admin reads, Template Designers edit), the
  academic pattern (action on `ir.actions.report`, domain on the staff models, read ACL on `ir.actions.report`).

## 4. The three new processes

Each is drawn first as a TO-BE `.drawio` in `~/HR Processes/Admin Docs/` in the style of
`~/HR Processes/Abdenour BPMN/TO BE Mohamed/RH_TOBE_02a_HS_Demande_Autorisation.drawio` (same lanes, shapes, colours,
legend, French labels): `RH_TOBE_11_Permission_Sortie.drawio`, `RH_TOBE_12_Ordre_Mission.drawio`,
`RH_TOBE_13_Attestation_Travail.drawio`.

### P1 Exit / absence permit (رخصة خروج / غياب)

A few hours out during a working day (personal errand, administration, family emergency).
- Built as a **leave type** "Exit / Absence Permit" in hours (`his_hr_documents/data`), no allocation, validated by
  the manager only (the form has a manager box and an HR signature, no HR decision). Reusing leave gives the
  approval flow, the "nobody decides their own leave" rule, the Executive Director rule for HR staff, the calendar
  and the attendance reconciliation for free.
- Required: reason (`private_name` is visible to the manager and HR only), date, exit time, return time.
- "Deposited before the exit": the employee files before the exit time; HR Admin may record one after the fact
  (emergency), with a reason, logged in the chatter.
- On approval: D3 is produced, numbered, stored in the file; the employee and HR Admin are notified.
- Pay: not deducted from annual leave; whether it is paid is HR's policy (open item; default: paid, like Medical
  Visit).

### P2 Mission order (تكليف بمهمة)

An employee sent outside the institute for work (ministry, partner, exam centre, trade fair).
- New model `his.hr.mission`: employee, job (stored at approval), department, destination, purpose, transport
  (company vehicle / own vehicle / public transport / plane / other + note), departure date-time, return date-time,
  `his_doc_ref`, PDF.
- States: draft → waiting (Executive Director) → approved → done | refused | cancelled.
- Filed by the employee's manager or by HR Admin, never by the employee for themselves (the form is an order).
- Decided by the Executive Director of the company (the form's signatory). Nobody decides their own: a mission of
  the Executive Director is decided by the HR Manager. Refusal needs a reason.
- On approval: D6 produced and numbered; a validated leave of type "Business Mission" (no allocation, paid, not
  deducted) is created over the dates so attendance, calendars and "who's out" agree; employee, manager and HR
  notified.
- Cancel after approval (HR Admin or the decider, reason required): the mission leave is cancelled, the PDF kept in
  the file, marked cancelled.
- Done: the employee or HR confirms the actual return date (shorter mission = the leave is shortened; longer =
  a new request, not an edit).

### P3 Work attestation on request (attestation de travail)

A current employee needs proof of employment (bank, visa, administration).
- New model `his.hr.work.attestation`: employee, purpose (optional), copies (1-5), `his_doc_ref`, PDF.
- States: requested → ready (generated, signed paper ready to collect) → handed over | cancelled.
- The employee requests from My Space ("Request a Work Attestation") or HR Admin requests on their behalf.
  One open request per employee. Vacataires (hourly teachers) are refused: they get the teaching attestation of
  academic HR.
- HR Admin gets a to-do; "Generate" produces D5 (start date from the first contract version, job from the current
  version, date of birth and place, social security number and address from the employee file) and moves to ready;
  missing data blocks generation with the list of what is missing.
- The employee is notified when it is ready; the PDF is in My Documents (the signed paper is the official copy);
  HR marks it handed over.
- The certificat de travail (D4) stays a departure document.

## 5. Rules and constraints

- English source strings + fr.po + ar.po; one font (the templates use the fonts of the HR files, available on the
  server: Noto/Amiri for Arabic, Carlito for Calibri).
- Arabic templates: RTL paragraph style (`rl-tb`, end alignment), names in FSI marks, Latin dates/years in LRI marks
  (the academic `his_ltr` helper, moved to `his_report_templates`).
- No new access to `hr.employee` for plain users; personal data printed on D5 is read in sudo by the generate action,
  which only HR Admin runs.
- Every new model joins the his_access_base policy tests; no ACL on `base.group_user`.
- Separation: nobody decides their own permit, mission or attestation.

## 6. Approaches considered

- **A. One template per document, letterhead swapped at print (chosen).** HR edits one file per document; the three
  companies stay identical by construction; the academic templates gain per-company letterheads for free. Cost: a
  small hook in the py3o pipeline.
- B. One report per company (33 reports). Simple engine, but HR edits three files for every wording change and they
  drift apart.
- C. A per-company template table in the engine (report × company → template). Most flexible, but it touches the
  draft/editor/history models of `his_report_templates` for a difference that is only the letterhead.
- For P1: a new model instead of a leave type was rejected (would duplicate approvals, calendar and attendance
  reconciliation).

## 7. Delivery

Three PRs, each with tests, one review, merge on green CI, staging install and a rolled-back smoke:
1. Engine + module skeleton: letterhead swap, company identity, register, template screen, py3o path for
   acknowledgements, shipped letterheads. `his_hr_documents` is new: `odoo-upgrade his_hr_documents --install` on
   staging.
2. The three processes P1-P3 with D3, D5, D6 (+ the three diagrams, outside the repo).
3. The other forms D1, D2, D4, D7, D8, D9, D10, D11, replacing the QWeb drafts they cover.

## 8. Open items for HR (defaults ship as settings or as stated)

- P1 paid or unpaid (default paid); maximum hours per permit (default none).
- P2 mission allowances / per diem: out of scope (Finance).
- D1 "deposit 7 days before" for annual leave: printed on the form; Odoo does not enforce it today (HR to decide).
- Wording of the contract D11 is HR's file as given (it names the Director of HIS as party 1 by name: the template
  reads the Director's name from the company instead).
- HTC and IRA identity values on staging: fictitious companies; set them on prod at go-live.

## 9. Calls after the design review (Fable 5.2, 2026-12-21)

These override the sections above where they differ.

1. **Letterhead swap by style name, not file name.** LibreOffice renames `Pictures/lh_first.jpg` to a hash on the
   first save (reproduced). The swap reads `styles.xml`, resolves the fill images whose `draw:display-name` is
   `lh_first` / `lh_next` to their `xlink:href`, and replaces those zip members. Hook: override
   `py3o.report._convert_single_report(result_path, model_instance, data)` in `his_report_templates` and rewrite the
   ODT before `super()`. The upload/apply check refuses a template of a flagged report that lost either named image.
   A test round-trips a template through LibreOffice and checks the swap still happens.
2. **System prints run as the system.** `_his_check_print` tests the real uid, so prints made by a business action
   (a manager approving leave, HR generating) use `with_user(SUPERUSER_ID)`, as
   `his_acad_contract._his_render_files(by_odoo=True)` does; `_his_request` too. Print buttons D1, D2, D10 put the
   employee, manager (team) and HR groups in `group_ids`; the record read rules keep each to what they may read.
3. **Wording differs per company**: HIS forms say «العامل», HTC and IRA «الموظف» (D1-D3, D7-D9). One template, a
   company field `his_doc_worker_term_ar` (HIS «العامل», others «الموظف»), printed through a py3o field.
4. **Signatory never guessed**: the name comes from `company.sudo().his_hr_director_user_id` only (no fallback to
   another company or the admin). Unset = the title is printed, the name line stays blank for the pen.
5. **Numbering in the business action**, not at print: approve (D6, D7, D8), effective (D4), generate (D5),
   departure registration (D9). Done in sudo with `with_company(document company)` and `sequence_date` = decision
   date; sequences `implementation="no_gap"`, one per company, created when `his_doc_code` is set; `his_doc_code` is
   unique across companies. A designer's test render or a reprint never takes a number.
6. **Company and layering**: each source model gives `_his_doc_company()` (the employee's company;
   `his.hr.departure` has no `company_id`). `his_report_templates` defines a hook `_his_letterhead(record)` that
   returns nothing; `his_hr_documents` overrides it with the company images, resolved at print (uploaded image, else
   the shipped file of the company's code; no stored default). The Arabic name/address fields `his_name_ar` /
   `his_address_ar` already exist (in `his_hr_academic`): move them down to the lowest module both depend on
   (likely `his_hr_base`) instead of duplicating them.
7. **Mission leave**: type "Business Mission" with `time_type=other`, HR-validated type, not requestable by
   employees (hidden from their type choice), created and validated in sudo by the approval, in days over the
   mission dates; skipped when the period has no working time; an overlap with an existing leave or permit blocks the
   approval with a message naming it; excluded from leave certificates.
8. **Personal data**: the document types of D4 and D5 are `hr_restricted` and `employee_visible`. D4 (now with
   birth date, social security number, address, as on HR's form) is no longer sent through the acknowledgement
   token link: HR prints it and hands it over (the leaver's login ends that day anyway).
9. **"Replaces" mechanism**: the existing QWeb records keep their `report_type`; new py3o reports are added.
   `hr.leave.type.his_doc_report_id` picks the exit-authorisation report per leave type (D3 / D7 / D8; empty = the
   QWeb certificate; none for missions). `_his_request` dispatches on `report.report_type`. Departure and hiring get
   an overridable report getter that `his_hr_documents` overrides. The old leave certificate loses its Print-menu
   binding.
10. **PR split adjusted**: the leave-type report field moves to PR 2 (D3 needs it); the py3o path of
    acknowledgements moves to PR 3 (first used there).
11. **IRA letterhead**: IRA's page has a body watermark that the cut-out loses. Open item for HR: blank letterhead
    files per company; until then the cut-outs.
