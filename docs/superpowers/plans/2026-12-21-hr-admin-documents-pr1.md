# HR administrative documents, PR 1: engine + module skeleton

Spec: `docs/superpowers/specs/2026-12-21-hr-admin-documents-design.md` (section 9 overrides). Scope: section 7
item 1 as adjusted by section 9 item 10 (no leave-type report field, no acknowledgement py3o path).

## Steps

1. **Letterhead images** (outside the repo, `~/sod-fix/ad-work/`): page 1 of each `DOCUMENTS_RH_*.pdf` at 150 dpi
   (1240 x 1754, the academic convention), body whited out, pale watermark pixels whitened. HIS ships the academic
   HIS letterhead (same design, first page full header, next pages seal only) so HIS prints stay identical; HTC and
   IRA ship the cut-outs, next = first.
2. **`his_report_templates`** (19.0.1.2.0)
   - `ir.actions.report.his_company_letterhead` (Boolean) and the hook `_his_letterhead(record)` on
     `ir.actions.report`, returning `{}` (`{"lh_first": bytes, "lh_next": bytes}` when overridden).
   - `models/letterhead.py`: resolve `draw:fill-image` by display name (else name) in `styles.xml`, write the new
     images to fresh members `Pictures/his_lh_*`, point the hrefs at them, add manifest entries (works when
     LibreOffice renamed the pictures to hashes or shares one file between both styles).
   - `py3o.report._convert_single_report` override: swap before `super()` when the report is flagged.
   - Upload/apply check: a flagged report refuses a file that lost `lh_first` or `lh_next`.
   - Tests: LibreOffice round trip (soffice odt -> odt) then swap; hook empty = file untouched; upload refusal.
3. **`his_hr_base`** (19.0.1.3.0): `res.company.his_name_ar` / `his_address_ar` moved here (lowest module under
   `his_hr_academic` and `his_hr_documents`); `his_hr_academic` 19.0.1.9.0 pre-migrate hands the field xmlids to
   `his_hr_base`, so a `-u his_hr_academic` alone never drops the columns.
4. **`his_hr_academic`**: `his_company_letterhead=True` on HR-03 (sheet), HR-04/05/06, HR-07, pay table.
5. **New `his_hr_documents`** (19.0.1.0.0, in CI `MODULES`): company fields (code HIS/HTC/IRA unique, legal name,
   address, employer number, worker term, letterhead uploads), tab "HR Documents", `_his_letterhead` override
   (uploaded image, else the shipped file of the code), shipped `static/letterhead/*.jpg`, per-company no-gap yearly
   register `N° 0001/RH/<CODE>/<YEAR>` created when the code is set, `res.company._his_doc_next_ref(date)`, menu
   HR Files > Configuration > Document Templates (+ read ACL on `ir.actions.report` for HR Admin), post-init hook
   (main company = HIS values if its code is empty). Tests: images resolution, register per company / year / no gap /
   not at print, end-to-end print of a flagged report on a second company.
6. fr.po + ar.po for every term; lint; bench (`-i his_hr_documents -u his_hr_base,his_report_templates,
   his_hr_academic,his_access_base`); field-move check on the existing bench db; rendered PDF looked at; HANDOFF.
