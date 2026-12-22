# Academic HR requests Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (native, one independent review at the end).

**Goal:** the six HR requests of 2026-12-22 in `his_hr_academic`.

**Architecture:** two groups and roles, two states on `his.acad.sheet`, a target on flat pay lines, one HR
document type fed from the contract form, one date on the contract, one reminder mixin on three models.

**Tech Stack:** Odoo 19, Python, XML; tests with `~/sod-fix/t.sh`.

**Spec:** `docs/superpowers/specs/2026-12-22-acad-hr-requests-design.md`

## Global Constraints

- UI source in English + complete `fr.po` and `ar.po`; Python comments in unaccented French or plain English.
- Buttons act in sudo after `check_group` and `check_access`; protected fields never written over RPC.
- noupdate mails and roles: an existing database is aligned by the migration `19.0.1.10.0`.
- Existing amounts: specialty head 120000, module lead 8000; domain head has no default amount.

## Review Focus

- An offer already "priced" at the upgrade: it can be submitted, validated and sent (Task 1).
- HR writes a rate over RPC once the offer is submitted: refused (Task 1).
- Two teachers for one module, or the same specialty in Fall then Spring: refused, naming the first (Task 3).
- A convened contract, already signed by hand, reprinted after a change: the date is cleared and its batch
  does not go to the director (Task 5).
- A selection mixing teachers with and without something to answer, or without an email: the others get
  their mail, the skipped names are shown (Task 6).

## Tasks

### Task 1: Offer validation
Files: `models/his_acad_sheet.py`, `models/hr_applicant.py`, `views/his_acad_sheet_views.xml`, `views/menus.xml`,
`security/*`, `data/his_acad_roles.xml`, `his_access_base/models/separation.py`,
`his_role_catalogue/tests/test_role_pairs.py`, `tests/common.py`, `tests/test_offer.py`, `tests/test_access.py`.
Produces: states `to_validate`, `validated`; group `group_acad_validator`, role `role_acad_validator`;
`action_submit_validation()` (hr), `action_validate()` (validator), `action_open_refuse()` /
`action_refuse(reason)` (validator, back to `priced`), `action_revise()` from the two new states back to
`priced`; `action_send()` from `validated` only. Pair (hr, validator) refused.
- [ ] Tests: full way; HR cannot validate; validator cannot send, submit or write; validator reads the price and
  opens the form; refusal needs a reason and tells HR; rate locked after submission; own offer not validated;
  no holder -> UserError; `action_send` from `priced` refused.
- [ ] Fail, implement, pass, commit.

### Task 2: PFE Manager
Files: `models/his_acad_mission.py`, `models/his_person.py`, views, security, roles, `separation.py`, `tests/test_mission.py`.
Produces: group `group_acad_pfe`, role `role_acad_pfe`; `QUALITY_KINDS = ("internship_report",)`;
`HisAcadMission._his_check_kind()` before and after each create, write, confirm.
- [ ] Tests: each manager creates and confirms their own kinds, not the other's; a kind changed to the other's is
  refused; PFE manager writes no remark. Fail, implement, pass, commit.

### Task 3: Designation bonuses
Files: `models/his_acad_pay.py`, `wizards/his_acad_pay_flat.py`, `views/his_acad_pay_views.xml`,
`views/his_acad_mission_views.xml`, `tests/test_mission.py`.
Produces: `FLAT_KINDS`, `FLAT_TARGETS = {kind: field}`; on line and wizard `flat_module_id`,
`flat_specialty_id`, `flat_faculty_id`; on the line `flat_key` (Char) with a unique index.
- [ ] Tests: target required; module twice in a semester refused, two modules for one teacher accepted;
  specialty refused in the other semester of the year, accepted the next year; removed fee can be entered again;
  domain head without amount refused; the label names the target. Fail, implement, pass, commit.

### Task 4: Moustachir scan per teacher
Files: `data/his_acad_document_types.xml`, `models/his_acad_contract.py`, `models/his_acad_pay.py`,
`models/res_company.py`, `wizards/his_acad_pay_settings.py`, views, `tests/test_pay_table.py`, `tests/test_pay_settings.py`.
Produces: type `doc_type_acad_moustachir`; `his.acad.contract.moustachir_scan` (Binary, compute/inverse, HR and
director groups excluded: `group_acad_hr` only) and `moustachir_scan_name`.
- [ ] Tests: missing paper refused with teacher and paper named; one scan serves both contracts of a teacher, copied
  once; next contract shows it; staff skipped; the teacher is never asked for it; nobody but HR reads or writes it.
  Fail, implement, pass, commit.

### Task 5: Signed by hand
Files: `models/his_acad_contract.py`, `models/his_acad_batch.py`, contract view, `data/his_acad_contract_mail.xml`,
`views/portal_templates.xml`, `tests/test_contract_signing.py`, `tests/test_module_changes.py`.
Produces: `his.acad.contract.teacher_signed_on` (Date, tracked, HR, convened only, not in the future).
- [ ] Tests: batch refused without it (add and send); future date and other states refused; cleared by a reprint;
  mail text. Fail, implement, pass, commit.

### Task 6: Reminders
Files: create `models/his_acad_remind.py`; `models/his_acad_{sheet,contract,renewal}.py`, views, mail data, `tests/test_remind.py`.
Produces: `his.acad.remind.mixin` with `action_his_remind()`; hooks `_his_remind_ready() -> bool`,
`_his_remind_email() -> str|False`, `_his_remind_send()`.
- [ ] Tests: one mail per waiting record in each of the four cases, logged; other states, closed survey and no email
  skipped or refused; only HR. Fail, implement, pass, commit.

### Task 7: Close
- [ ] Migration `19.0.1.10.0` (contract mail recreated, Quality role description), version, fr/ar, README, HANDOFF.
- [ ] Render the changed screens; full CI replay; independent review; fixes; PR; merge; staging smoke.
