# Academic HR Implementation Plan (roadmap + PR 1 and PR 2 in detail)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task (**Native**, chosen by the Director on 2026-12-11), **with one independent reviewer at the end of EACH task** (not only at the end of the branch). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring the five academic HR processes (RH_ACAD TO-BE) into Odoo, starting with the removal of Campus+/InSite and the shared foundation.

**Architecture:** Catalogue in `his_academic_base`; one new module `his_hr_academic` for the processes, the decision log, the n8n import and write-back queue and the rate tables; a computed `his_is_vacataire` flag in `his_hr_base` that the other HR modules use to leave teachers out. n8n is plumbing only (spec section 4, approach X).

**Tech Stack:** Odoo 19 Community (Python 3.12, XML views, `TransactionCase` tests), n8n (public API), Google Sheets API (service account), OCA `report_py3o` (from PR 3).

**Spec:** `docs/superpowers/specs/2026-12-11-hr-academic-design.md` (approved 2026-12-11).

## Global Constraints

- Source strings in **English**; every new term in `i18n/fr.po` **and** `i18n/ar.po` of its module (CI language test is strict on fr).
- State keys in English snake case; their French labels are the drawio's words (spec section 8).
- Roles by job position only (`his.role` + `hr.job.role_ids`); never a named user in code or data.
- Every validation, rejection, hold writes one `his.acad.step` line (user, date-time, decision, reason); a rejection or hold without a reason is refused.
- Nothing writes to Google Sheets except the FLP columns contract (X), payment annex 01 (AO), payment annex 02 (BA), keyed on `HIS_ID`.
- No secret (Odoo API key, n8n key, Google key) in the repo, a log, a chatter message or a workflow export.
- New module → add to `MODULES` in `.github/workflows/ci.yml`. CI floor: 400 tests, lint (ruff 0.16.7 incl. `.md` code blocks, pylint-odoo), gitleaks.
- Any new field on `hr.employee` carries `groups=` (POS loads `hr.employee`, HANDOFF trap 3).
- Staging install / uninstall / `-u` only after the Director's explicit OK; never prod.
- Tests that check access use `with_user(...)` and `invalidate_all()` (HANDOFF trap 4).
- **Screens use the existing HR design system** (Director, 2026-12-11): the `o_his_ui` classes of `his_hr_base` (`his_ui.scss`), HIS navy `#003874` / teal `#00acc0`, Figtree, sharp corners (radius 0 on controls, cards ≤ 4px). No new palette, never edit `his_theme`; verify screens by rendering them and looking.

## Review Focus

1. **n8n sends the same batch twice, or a row half-applied then retried** → one record, no duplicate pay line or contract. Pinned in Task 2.5 (`test_same_row_twice_is_one_record`, `test_failed_row_is_retried_cleanly`).
2. **A stale write-back value lands after a newer one** (two changes to the same FLP cell before n8n polls) → only the newest value is sent. Pinned in Task 2.6 (`test_newer_value_supersedes_pending`).
3. **A salaried employee who also teaches** → keeps their contract type, stays on the pay sheet and the time clock. Pinned in Task 2.3 (`test_staff_member_is_not_vacataire`).
4. **A plain employee or the admissions n8n account calling the import method** → refused. Pinned in Task 2.5 (`test_submit_refused_without_integration_group`).
5. **A rate missing for an unusual grade/domain pair** (e.g. EDU, PhD) → a clear error naming the pair, never a silent 0 DA. Pinned in Task 2.7 (`test_missing_rate_raises`).

---

## Roadmap (spec section 16)

| PR | Branch | Content | Needs before it starts |
|---|---|---|---|
| 1 | `chore/remove-campus-insite` | delete Campus+ and InSite, decision record | Director's OK to uninstall on staging **before** the merge |
| 2 | `feature/hr-academic-foundation` | catalogue, `his_is_vacataire`, `his_hr_academic` (groups, roles, decision log, import, write-back, rates, integration account), exclusions, W0 | n8n API key (Task 2.10 only) |
| 3 | `feature/hr-documents-py3o` | vendor `report_py3o`, Dockerfile (LibreOffice + fonts), template screen | none (shared with the HR PDFs work) |
| 4 | `feature/hr-academic-01` | process 01, Online Jobs (`website`, `website_hr_recruitment`, `google_recaptcha`), academic application page, W6 CV pool | Faculty Affairs' interview grid wording; Google service account shared on the Faculty Affairs sheet |
| 5 | `feature/hr-academic-02` | process 02, teacher portal (sheets, contracts, uploads), W1/W1b FLP read + contract write-back | HR-03, HR-04 templates (.docx); HR-05/HR-06 already in `HR Processes/Docs/` |
| 6 | `feature/hr-academic-03` | process 03, W3 attendance, milestones, payment write-back, missions and flat fees | Registrar's day-code mapping; mission fee formula confirmed by Faculty Affairs; service account shared on the Registrar sheet |
| 7 | `feature/hr-academic-04` | process 04, renewal survey in the portal, W2 catalogue import | — |
| 8 | `feature/hr-academic-05` | process 05 attestations | attestation template |
| 9 | `feature/hr-academic-golive` | load Fall 2026 + Cohort 02 as history (no write-back) | Spring 2027 cut-over date |

PRs 3–9 each get their own detailed plan, written just before they start, appended to this file. Every PR: tests per transition and role, fr + ar, `docs/HANDOFF.md` updated, one independent review, merge on green CI, then the HIS-MEMORY sync (push + PR + merge of the memory folder).

---

## PR 1 — Remove Campus+ and InSite

### Task 1.1: Remove the three modules and every reference

**Files:**
- Delete: `campus_teacher_management/`, `campus_identity_bridge/`, `insite_recruitment/`
- Modify: `.github/workflows/ci.yml:17` (drop the three names from `MODULES`)
- Modify: `his_hr_recruitment/models/hr_job.py` (delete `_check_not_campus`, starts line 29)
- Modify: `his_hr_recruitment/tests/test_job_request.py` (delete `test_campus_job_cannot_be_staff`, line 143)
- Modify: `his_hr_recruitment/tests/test_pipeline.py:30-38` (delete the `campus.submission` / `campus_hiring_state` guards)
- Modify: `his_hr_recruitment/__manifest__.py:11` and `his_hr_recruitment/README.md:6-7` (drop the Campus+/InSite sentences)
- Modify: `his_access_base/tests/test_langue_interface.py:30` (drop `"campus.subject,name"` from `CONTENU`)
- Modify: `README.md` (module table) and `docs/HANDOFF.md` (sections 2, 5, 6: Campus+/InSite gone; the "Campus+ adds one2many fields" gap closed)
- Create: `docs/decisions/2026-12-11-academic-hr-scope.md` (D1–D9, Q2–Q9, the review answers of spec section 5, the date and "Director")

**Interfaces:** Consumes nothing. Produces a repo with no `campus_*` / `insite_*` module; `his_hr_lifecycle/tests/test_departure.py:225` stays (it still passes: no `campus.`/`insite.` model exists).

- [ ] **Step 1: Delete the modules and edit the files listed above.**
- [ ] **Step 2: Prove nothing references them**

Run: `grep -rn --exclude-dir=.worktrees --exclude-dir=docs -E "campus_teacher_management|campus_identity_bridge|insite_recruitment|campus\.subject|campus_hiring_state|job_campus_teacher" .`
Expected: no output.

- [ ] **Step 3: Lint and the affected suites locally**

Run the CI lint replay (ruff check, ruff format --check, pylint-odoo on `MODULES`), then `-i his_hr_recruitment,his_access_base,his_hr_lifecycle --test-enable` on a fresh local database.
Expected: lint clean; 0 failures, 0 errors.

- [ ] **Step 4: Commit**

```bash
git add -A
git commit -m "[REM] Campus+ et InSite retires : Campus+ est une entite separee"
```

### Task 1.2: Staging uninstall (before the merge) and PR

**Order matters:** a merge redeploys staging with an image that no longer carries the code. An installed module without code leaves stored views on `hr.applicant` that point at missing fields, and the applicant form stops opening. Uninstall first, merge second.

- [ ] **Step 1: Ask the Director for the OK** to uninstall on staging and delete the Campus+ applicants (data worthless, D1). Do not continue without it.
- [ ] **Step 2: Back up, then delete the Campus+ applicants and uninstall** (staging container, `odoo shell -d his_dev`):

```python
job = env.ref("campus_teacher_management.job_campus_teacher")
env["hr.applicant"].with_context(active_test=False).search([("job_id", "=", job.id)]).unlink()
env["ir.module.module"].search(
    [("name", "in", ["insite_recruitment", "campus_identity_bridge", "campus_teacher_management"])]
).button_immediate_uninstall()
env.cr.commit()
```

Expected: the three modules `uninstalled`; `select count(*) from hr_applicant` = 1 (the fictitious staff applicant); `campus_%`/`insite_%` tables gone.

- [ ] **Step 3: Open the applicant form on staging as an HR recruiter.** Expected: it opens (the "users without Campus+ rights crash" gap is gone).
- [ ] **Step 4: Push, open the PR, wait for green CI and the review, merge.** Then sync the memory repo.

---

## PR 2 — Foundation

### Task 2.1: Academic catalogue in `his_academic_base`

**Files:**
- Create: `his_academic_base/models/his_academic_semester.py`, `his_academic_specialty.py`, `his_academic_group.py`, `his_academic_module.py`
- Modify: `his_academic_base/models/__init__.py`, `his_academic_base/models/his_person.py`, `his_academic_base/security/ir.model.access.csv`, `his_academic_base/__manifest__.py` (version `19.0.1.1.0`, new view file)
- Create: `his_academic_base/views/his_academic_catalogue_views.xml` (list/form/search, no menu: menus live in `his_hr_academic`)
- Create: `his_academic_base/i18n/ar.po`; Modify: `his_academic_base/i18n/fr.po`
- Test: `his_academic_base/tests/__init__.py`, `his_academic_base/tests/test_catalogue.py`

**Interfaces:**
- Produces:
  - `his.academic.semester`: `name` (computed "2026-2027 Fall"), `academic_year` Char (`2026-2027`, required, format `YYYY-YYYY`), `season` Selection `[("fall","Fall"),("spring","Spring")]`, `date_start`, `date_end` (required, start < end), `renewal_deadline` Date. SQL unique (`academic_year`, `season`).
  - `his.academic.specialty`: `code` (unique), `name`, `faculty_id` → `his.faculty` (required), `parent_id` → self.
  - `his.academic.group`: `name` (unique per semester, e.g. `L1-MI-G1-FR`), `level` Selection `L1,L2,L3,M1,M2`, `faculty_id`, `specialty_id`, `language` Selection `ar,fr,en`, `semester_id`.
  - `his.academic.module`: `code` (unique), `name`, `faculty_id` (required), `specialty_id`, `level`, `semester_number` Integer 1–10, `unit_type` Selection `uef,uem,ued,uet`, `hours_lecture`/`hours_td`/`hours_tp` Float (weekly), `weeks` Integer, `coefficient`, `credits`, `language`, `rate_domain` Selection `[("sb","S.B"),("info","INFO"),("eco","ECO"),("law_edu","LAW-EDU")]` computed-stored-editable from `faculty_id.code` (MI→info, SEGC→eco, SHS/DSP/EDU→law_edu, ST→sb).
  - Module constant `TEACHING_MODES = [("classroom","Classroom"),("enhanced","Enhanced"),("live","Live"),("flipped","Flipped"),("digital","Digital")]` in `his_academic_module.py`.
  - On `his.person`: `rang_academique` gains `("VAC","Part-time Lecturer")`, `("PHD","PhD Candidate")`, `("PRO","Professional")` via `selection_add`; `his_faculty_number` Char(9), unique when set, digits only.
- ACL: read for `base.group_user`; create/write/unlink for `base.group_system` (the academic groups get write in Task 2.4).

- [ ] **Step 1: Write the failing tests** in `test_catalogue.py`:

```python
def test_rate_domain_follows_faculty(self):
    self.assertEqual(self._module("MI").rate_domain, "info")
    self.assertEqual(self._module("SEGC").rate_domain, "eco")
    for code in ("SHS", "DSP", "EDU"):
        self.assertEqual(self._module(code).rate_domain, "law_edu")
    self.assertEqual(self._module("ST").rate_domain, "sb")


def test_semester_dates_and_unicity(self):
    with self.assertRaises(ValidationError):
        self._semester("2026-2027", "fall", "2027-02-04", "2026-10-17")
    self._semester("2026-2027", "fall", "2026-10-17", "2027-02-04")
    with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
        self._semester("2026-2027", "fall", "2026-10-17", "2027-02-04")


def test_faculty_number_is_nine_digits_and_unique(self):
    teacher = self._teacher()
    with self.assertRaises(ValidationError):
        teacher.his_faculty_number = "2566140"
    teacher.his_faculty_number = "256614001"
    with self.assertRaises(ValidationError):
        self._teacher().his_faculty_number = "256614001"


def test_new_ranks(self):
    self.assertEqual(self._teacher(rang_academique="VAC").rang_academique, "VAC")
```

The helper `_module(faculty_code)` uses the six `his.faculty` records (codes DSP, MI, SHS, ST, SEGC, EDU), creating them in `setUpClass` when absent.

- [ ] **Step 2: Run them, expect FAIL** (`-i his_academic_base --test-enable --test-tags /his_academic_base`): models do not exist.
- [ ] **Step 3: Implement the four models, the `his.person` additions, ACL, views, fr + ar.**
- [ ] **Step 4: Run them, expect PASS.**
- [ ] **Step 5: Commit** `[ADD] Referentiel academique : semestres, specialites, groupes, modules`.

### Task 2.2: `his_is_vacataire` and the Vacataire contract type in `his_hr_base`

**Files:**
- Modify: `his_hr_base/data/hr_contract_type_data.xml` (new record `contract_type_dz_vacataire`, name "Vacataire", same block as `contract_type_dz_temps_partiel`)
- Modify: `his_hr_base/models/hr_employee.py`
- Modify: `his_hr_base/i18n/fr.po`, `his_hr_base/i18n/ar.po`, `his_hr_base/__manifest__.py` (version bump)
- Test: `his_hr_base/tests/test_vacataire.py`

**Interfaces:**
- Produces: `hr.employee.his_is_vacataire` Boolean, `compute="_compute_his_is_vacataire"`, `store=True`, `groups="hr.group_hr_user"`, depends `version_id.contract_type_id`; true when the current version's contract type is `his_hr_base.contract_type_dz_vacataire`.

- [ ] **Step 1: Failing tests:** `test_vacataire_version_sets_flag` (employee whose version has the Vacataire type → `True`); `test_staff_member_is_not_vacataire` (CDI employee → `False`).
- [ ] **Step 2: FAIL. Step 3: implement. Step 4: PASS.**
- [ ] **Step 5: Commit** `[ADD] Type de contrat Vacataire et indicateur his_is_vacataire`.

### Task 2.3: Leave vacataires out of the other staff processes

**Files:**
- Modify: `his_hr_qvp/models/his_hr_qvp_campaign.py:64` (add `("his_is_vacataire", "=", False)` to the employee search)
- Modify: `his_hr_training/models/his_hr_training_need.py:155` (same)
- Modify: `his_hr_lifecycle/models/report_personnel_register.py` (`_get_report_values`: drop vacataires from the employees printed)
- Modify: `his_hr_leave/models/hr_employee.py` (`his_annual_accruing` is `0.0` for a vacataire)
- Test: one test per module, in its existing test package: `test_vacataire_left_out_of_campaign`, `test_vacataire_left_out_of_training_needs`, `test_vacataire_not_in_personnel_register`, `test_vacataire_accrues_no_leave`
- Modify: `docs/HANDOFF.md` §6 — "Metabase headcount questions: filter out contract type Vacataire (done in Metabase, not in the repo)".

**Interfaces:** Consumes `hr.employee.his_is_vacataire` (Task 2.2). Check each module's manifest already depends (directly or not) on `his_hr_base`; add it where missing.

Pay sheet and time clock are handled by the version flags in Task 2.8.

- [ ] **Step 1: Failing tests (one per module, each creating one CDI and one Vacataire employee and asserting only the CDI one is selected).**
- [ ] **Step 2: FAIL. Step 3: add the domain / guard. Step 4: PASS** (`-u his_hr_qvp,his_hr_training,his_hr_lifecycle,his_hr_leave`).
- [ ] **Step 5: Commit** `[IMP] Les vacataires restent hors conges, QVP, formation et registre du personnel`.

### Task 2.4: Module `his_hr_academic`: groups, roles, menus

**Files:**
- Create: `his_hr_academic/__init__.py`, `__manifest__.py` (version `19.0.1.0.0`; depends `his_academic_base`, `his_hr_base`, `his_hr_dossier`, `his_hr_lifecycle`, `his_hr_recruitment`, `his_hr_pay`, `his_hr_time`, `his_access_base`, `survey`), `README.md`
- Create: `his_hr_academic/security/his_hr_academic_security.xml` (privilege "Academic HR" under the HIS heading of `his_role_catalogue/data/his_privilege_heading.xml` pattern; groups `group_acad_hr`, `group_acad_pedagogy`, `group_acad_director`, `group_acad_quality`, `group_acad_campus`, `group_acad_integration`; the groups are independent, no implication between them: the spec's table gives each distinct powers)
- Create: `his_hr_academic/security/ir.model.access.csv` (catalogue write for `group_acad_hr` and `group_acad_pedagogy`; the Task 2.5–2.7 models)
- Create: `his_hr_academic/views/menus.xml` (root "Academic HR", visible to the five business groups; Configuration > Catalogue (semesters, specialties, groups, modules), Rates, Import log, Write-back queue)
- Modify: `his_role_catalogue/__manifest__.py` (depend on `his_hr_academic`), Create: `his_role_catalogue/data/his_acad_roles.xml` (`<data noupdate="1">`, **no** `forcecreate="0"`, same comment as `his_hr_roles.xml`): `role_acad_faculty_affairs`, `role_acad_pedagogy`, `role_acad_director`, `role_acad_quality`, `role_acad_campus` (kind employee) and `role_n8n_academic` (kind service → `group_acad_integration`)
- Modify: `.github/workflows/ci.yml` (`MODULES` += `his_hr_academic`)
- Create: `his_hr_academic/i18n/fr.po`, `ar.po`
- Test: `his_hr_academic/tests/test_access.py`

**Interfaces:** Produces the six group xmlids `his_hr_academic.group_acad_*` and the six role xmlids `his_hr_academic.role_acad_*` / `his_hr_academic.role_n8n_academic` (ruling at build time: the roles ship in `his_hr_academic/data/his_acad_roles.xml`, not in `his_role_catalogue`, so the catalogue does not depend on a module staging has not installed).

- [ ] **Step 1: Failing test** `test_plain_employee_sees_no_academic_menu` and `test_role_on_post_grants_group` (a job with `role_acad_pedagogy` → its employee's user is in `group_acad_pedagogy`).
- [ ] **Step 2: FAIL. Step 3: implement. Step 4: PASS.**
- [ ] **Step 5: Commit** `[ADD] his_hr_academic : groupes, roles par poste, menus`.

### Task 2.5: Import log and `submit` (n8n → Odoo)

**Files:**
- Create: `his_hr_academic/models/his_acad_import.py`, `his_hr_academic/views/his_acad_import_views.xml`
- Test: `his_hr_academic/tests/test_import.py`

**Interfaces:**
- Produces `his.acad.import`: `source` Selection `[("flp","FLP sheet"),("registrar_catalogue","Registrar catalogue"),("registrar_attendance","Registrar attendance"),("cv_pool","CV pool"),("n8n_failure","n8n failure")]`, `key` Char, `payload` Json, `payload_hash` Char(64), `state` Selection `[("received","Received"),("applied","Applied"),("review","Needs Review"),("error","Error")]`, `message` Text, `res_model` Char, `res_id` Integer, `resolution` Json (a human's choice for a `review` row, reused on the next import of the same key). SQL unique (`source`, `key`).
- `@api.model def submit(self, source: str, rows: list[dict]) -> dict` — each row `{"key": str, "data": dict}`; returns `{"applied": int, "unchanged": int, "review": int, "error": int, "received": int}`. Refused (`AccessError`) unless the user is in `group_acad_integration` or is a superuser. Hash = SHA-256 of `json.dumps(data, sort_keys=True, ensure_ascii=False)`. Same key + same hash → unchanged. New or changed → stored, then `getattr(self, f"_his_apply_{source}", None)` is called on the row inside `self.env.cr.savepoint()`; no handler → `received`; exception → `error` with the message, and the savepoint rolled back.
- Handlers `_his_apply_<source>(self) -> None` are added by PRs 4–7; they set `state`, `res_model`, `res_id`.
- `@api.model def report_failure(self, workflow: str, message: str, key: str = "") -> int` — integration group only; creates an `n8n_failure` row in state `error` (key = `"<workflow>:<key or timestamp>"`) and a to-do activity for the first user of `group_acad_hr`, which Odoo's own mail notifies; returns the row id. Called by W0.

- [ ] **Step 1: Failing tests:**
  - `test_same_row_twice_is_one_record` (two `submit` calls with identical rows → one `his.acad.import`, second result `unchanged == 1`)
  - `test_changed_row_is_reapplied` (handler patched to count calls → called twice for two different payloads of one key)
  - `test_failed_row_is_retried_cleanly` (handler raising on the first call → `error`, no partial write; second submit with the same payload re-runs it and reaches `applied`)
  - `test_submit_refused_without_integration_group` (a plain user, and a user with only `role_n8n_service`'s groups → `AccessError`)
  - `test_unknown_source_rejected` (`ValueError`)
  - `test_report_failure_creates_error_row_and_activity`
- [ ] **Step 2: FAIL. Step 3: implement. Step 4: PASS.**
- [ ] **Step 5: Commit** `[ADD] Journal d'import idempotent pour n8n`.

### Task 2.6: Write-back queue (Odoo → FLP sheet)

**Files:**
- Create: `his_hr_academic/models/his_acad_writeback.py`, `his_hr_academic/views/his_acad_writeback_views.xml`
- Test: `his_hr_academic/tests/test_writeback.py`

**Interfaces:**
- Produces `his.acad.writeback`: `sheet` Selection `[("flp","FLP sheet")]`, `row_key` Char (`HIS_ID`), `column` Selection `[("contract","Contract"),("payment_a1","Payment Annex 01"),("payment_a2","Payment Annex 02")]`, `value` Char, `state` Selection `[("pending","Pending"),("done","Written"),("superseded","Superseded"),("error","Error")]`, `attempts` Integer, `last_error` Text.
- `@api.model def _his_queue(self, row_key: str, column: str, value: str) -> "his.acad.writeback"` — marks any `pending` line with the same `row_key` + `column` `superseded`, creates a new `pending` line. Refuses a `row_key` flagged as history (PR 9 adds the flag; until then no check).
- `@api.model def pending(self, limit: int = 100) -> list[dict]` → `[{"id", "sheet", "row_key", "column", "value"}]`, oldest first; integration group only.
- `@api.model def confirm(self, done_ids: list[int], errors: dict | None = None) -> bool` — `done_ids` → `done`; `errors` (`{id: message}`) → `attempts += 1`, `last_error`; at 5 attempts → `error` and a to-do activity on the line for the first user of `group_acad_hr`.
- Allowed values (spec 8.2, 8.3): contract → `عقد التدريس` / `عقد التدريس بمنهجية الصف المعكوس` / `ملحق عقد التدريس`; payment → `لم تبدأ` / `متواصلـة` / `تم الدفع` (exact strings of the sheet's dropdowns, including the tatweel in `متواصلـة`). Anything else → `ValueError`.

- [ ] **Step 1: Failing tests:** `test_newer_value_supersedes_pending`, `test_confirm_marks_done`, `test_five_errors_raise_activity`, `test_only_owned_columns_and_values` (`column="teacher"` or an unknown value → `ValueError`), `test_pending_refused_without_integration_group`.
- [ ] **Step 2: FAIL. Step 3: implement. Step 4: PASS.**
- [ ] **Step 5: Commit** `[ADD] File de reecriture vers la feuille FLP (3 colonnes)`.

### Task 2.7: Hourly rates

**Files:**
- Create: `his_hr_academic/models/his_acad_rate.py`, `his_hr_academic/data/his_acad_rate_data.xml` (`noupdate="1"`), `his_hr_academic/views/his_acad_rate_views.xml`
- Test: `his_hr_academic/tests/test_rate.py`

**Interfaces:**
- Produces `his.acad.rate`: `family` Selection `[("in_presence","In-presence"),("flipped_content","Flipped/Digital content (annex 01)"),("flipped_inclass","Flipped in-class (annex 02)")]`, `grade` Selection (the `rang_academique` keys + `("any","Any grade")`), `domain` Char (faculty code `MI/SEGC/SHS/DSP/ST/EDU` for in-presence; `sb/info/eco/law_edu` for flipped), `amount` Float (DA per hour). SQL unique (`family`, `grade`, `domain`).
- `@api.model def _his_hourly_rate(self, family: str, grade: str, domain: str) -> float` — exact match, else the `any` grade row, else `UserError` naming the three values.
- Seed values (spec section 10; in-presence stored as the full rate = 2,500 + supplement):

| in_presence | MI | SEGC | SHS | DSP | ST | EDU |
|---|---|---|---|---|---|---|
| PROF | 4200 | 3800 | 3200 | 3200 | 3800 | 3200 |
| MCA | 3600 | 3600 | 3000 | 3000 | 3600 | 3000 |
| MCB | 3400 | 3300 | 2800 | 2800 | 3300 | 2800 |
| MAA | 3200 | 3000 | 2800 | 2800 | 3000 | 2800 |
| VAC, PHD, PRO | 3000 | 2500 | 2500 | 2500 | 2500 | 2500 |

MAB is absent from the grid: it gets no row, so `_his_hourly_rate` raises for it (Faculty Affairs adds the row).
  flipped_content, grade `any`: sb 3750, info 4850, eco 4850, law_edu 4250. flipped_inclass, grade `any`: sb 3750, info 5450, eco 5050, law_edu 4450.

- [ ] **Step 1: Failing tests:** `test_in_presence_by_grade_and_department` (PROF/MI 4200, MCA/DSP 3000 — the "HR ACADEMIC" tab's own figures —, VAC/SEGC 2500), `test_flipped_same_for_every_grade` (PROF and VAC on `info` → 4850; `law_edu` → 4250), `test_annex_02_prof_row` (`eco` → 5050), `test_missing_rate_raises` (`("in_presence","MAB","MI")` → `UserError` whose message contains `MAB` and `MI`).
- [ ] **Step 2: FAIL. Step 3: implement + seed. Step 4: PASS.**
- [ ] **Step 5: Commit** `[ADD] Grilles horaires des enseignants (presentiel, inverse, annexe 02)`.

### Task 2.8: Vacataire versions off the pay sheet and the time clock

**Files:**
- Create: `his_hr_academic/models/hr_version.py`
- Test: `his_hr_academic/tests/test_vacataire_version.py`

**Interfaces:** Consumes `his_hr_base.contract_type_dz_vacataire`, `hr.version.his_on_pay_sheet` (`his_hr_pay`), `hr.version.his_time_tracked` (`his_hr_time`). In `create` and `write`, a version whose `contract_type_id` is Vacataire gets both flags `False`.

- [ ] **Step 1: Failing tests:** `test_vacataire_version_off_pay_and_time`; `test_staff_version_untouched` (a CDI version keeps both flags `True`).
- [ ] **Step 2: FAIL. Step 3: implement. Step 4: PASS.**
- [ ] **Step 5: Commit** `[IMP] Version vacataire hors feuille de paie et pointage`.

### Task 2.9: Decision log `his.acad.step`, mixin and reason dialog

**Files:**
- Create: `his_hr_academic/models/his_acad_step.py`, `his_hr_academic/wizards/__init__.py`, `his_hr_academic/wizards/his_acad_reason_wizard.py`, views `his_acad_step_views.xml`, `his_acad_reason_wizard_views.xml`
- Test: `his_hr_academic/tests/test_step_log.py`

**Interfaces:**
- Produces `his.acad.step` (shape of `his_purchase_finance/models/his_purchase_step.py:79-110`): `res_model` Char, `res_id` Integer, `res_name` Char, `step` Char (the transition's code, e.g. `need_validate`), `user_id` (required, readonly), `date` Datetime (default now, readonly), `decision` Selection `[("done","Done"),("approved","Approved"),("rejected","Rejected"),("on_hold","On Hold"),("released","Released")]`, `reason` Text. Read-only for everyone (ACL read for the five business groups, no write/unlink).
- `@api.model def _his_log(self, record, step: str, decision: str = "done", reason: str | bool = False) -> "his.acad.step"` — written in `sudo()`, user from `self.env.uid`; `rejected` or `on_hold` without a non-blank reason → `UserError`.
- `his.acad.steps.mixin` (AbstractModel): `his_step_ids` computed Many2many to `his.acad.step` (`res_model = self._name`, `res_id = record.id`), shown as a read-only "Decisions" notebook page by each process form (PRs 4–8).
- `his.acad.reason.wizard` (TransientModel): `res_model`, `res_ids` (Json), `method` Char, `reason` Text required; `action_confirm()` calls `records.<method>(reason=self.reason)`. Only methods listed in the target model's `_his_reason_methods` tuple are callable (no arbitrary method name).

- [ ] **Step 1: Failing tests:** `test_log_records_user_date_decision_reason`, `test_reject_without_reason_refused`, `test_log_survives_record_deletion` (the step line keeps `res_name`), `test_wizard_only_calls_whitelisted_methods`, `test_step_lines_are_read_only` (a `group_acad_hr` user cannot write or unlink a line).
- [ ] **Step 2: FAIL. Step 3: implement. Step 4: PASS.**
- [ ] **Step 5: Commit** `[ADD] Journal des decisions academiques et fenetre de motif`.

### Task 2.10: Integration account and the n8n error workflow (W0)

**Files:**
- Create: `his_hr_academic/data/his_acad_service_user.xml` (`noupdate="1"`: user `svc_n8n_academic`, `his_account_type` `service`, `his_role_ids` = `role_n8n_academic`, no password, no API key)
- Create: `deploy/n8n/README.md` (what each workflow does, its credentials **by name only**, how to import), `deploy/n8n/w0_error_alert.json`
- Test: `his_hr_academic/tests/test_access.py` (add `test_service_account_has_only_integration_group`)

- [ ] **Step 1: Failing test, implement the data file, PASS, commit** `[ADD] Compte de service n8n academique`.
- [ ] **Step 2: Prerequisites (checked on staging 2026-12-11: n8n 2.36.9, public API on, n8n reaches Odoo; no Google service-account credential and no SMTP credential yet).** Ask the Director for a fresh n8n API key (the only one, "Code", dates from 2026-09-07); never stored on disk, passed through an environment variable for the session only. The Google service-account JSON key is entered by the Director directly in the n8n UI as a "Google Service Account" credential named `Google - HIS academic` (it never passes through the session); needed from PR 5 on.
- [ ] **Step 3: Create W0 through the n8n API**: Error Trigger → HTTP Request `POST /json/2/his.acad.import/report_failure` with the `Odoo - svc_n8n_academic` credential, body = workflow name, execution URL + error message, row key if present; retries 3. No SMTP credential needed: Odoo notifies Faculty Affairs. If Odoo itself is unreachable, the failure stays in n8n's execution list. Set W0 as the error workflow of every academic workflow created later.
- [ ] **Step 4: Delete the inactive Campus+ and probe workflows** (`My workflow`, `Campus+ 3-row TEST (temp)`, `verify subject mapping (no POST)` and the seven probes); keep `Admission Workflow`. Export W0 to `deploy/n8n/w0_error_alert.json` and check it carries no secret (`gitleaks detect --no-git -s deploy/n8n`).
- [ ] **Step 5: Mint the Odoo API key** for `svc_n8n_academic` on staging from an `odoo shell` (Odoo's screen only makes keys for the logged-in user; see `deploy/n8n/README.md`) and store it **only** as an n8n credential named `Odoo - svc_n8n_academic`, never printed. Steps 2-5 run after the staging install of PR 2 (ruling at build time: the service user and `report_failure` exist only then).
- [ ] **Step 6: Commit** `[ADD] n8n : flux d'alerte W0 exporte (sans secret)`.

### Task 2.11: Ship PR 2

- [ ] **Step 1:** Full local CI replay (lint + all modules `--test-enable`). Expected: green, ≥ 400 tests.
- [ ] **Step 2:** `docs/HANDOFF.md`: modules table (+ `his_hr_academic`), state section, the Metabase filter note, the n8n W0 line.
- [ ] **Step 3:** Push, PR, independent review, merge on green CI, memory-repo sync.
- [ ] **Step 4:** With the Director's OK: `odoo-upgrade his_hr_academic --install` on staging (≈1 min after the webhook); check each role's menu in French and Arabic.

---

## PR 3 — Documents from LibreOffice templates (`feature/hr-documents-py3o`)

Spec section 11; shared with the HR PDFs work (memory: report_py3o tested OK on 19.0 on 2026-12-06,
GO 2026-12-07 with security baselines). No academic document yet: HR-05 / HR-06 defaults arrive
with process 02 (PR 5). This PR delivers the engine, the runtime and the template screen.

### PR 3 constraints (in addition to the Global Constraints)

- Runtime pinned: `libreoffice-writer-nogui` (Ubuntu 24.04 of the pinned Odoo image), fonts
  `fonts-crosextra-carlito fonts-crosextra-caladea fonts-liberation2 fonts-noto-core fonts-hosny-amiri`,
  Python `py3o.template==0.10.0 py3o.formats==0.3`. One script installs them, used by the
  `Dockerfile` **and** the CI test job (the job runs in the official image).
- Fonts: the Campus+ Word models use Hacen Liner and Sakkal Majalla (commercial, not
  redistributable). Shipped templates use free fonts (Amiri / Noto Naskh Arabic for Arabic,
  Carlito / Liberation for Latin). If HIS holds licences, the real fonts are added on the server,
  never in the repo. *Default, to be confirmed by the Director.*
- Templates are ODT with LibreOffice **user fields** `py3o.<expr>`; uploads are checked as ODT
  (zip whose `mimetype` entry is `application/vnd.oasis.opendocument.text`), anything else refused.
- Upload, replace and reset are restricted to a new trusted group **Template Designer**
  (templates run unsandboxed Python). Faculty Affairs / HR read and download only.
- `report_py3o` is vendored (OCA 19.0, commit `8f62a3d`, 2026-12-10) with `VENDOR.md`; it is a
  dependency of the new module and **in `VENDORED`** (ruling 3.1: its test report loads as data,
  its 14 tests pass without demo). Our module's tests prove rendering (Arabic, ODT and PDF).

### PR 3 Review Focus

1. A non-ODT upload (.docx, any zip, empty, > 10 MB) → refused with a clear message, nothing stored.
2. A user outside Template Designer (Faculty Affairs, HR admin, plain user) uploads through the
   screen **or** straight on `py3o.template` over RPC → refused.
3. A template whose field expression fails → the print fails with a readable error naming the
   template; no attachment written.
4. Reset to default after a bad upload → the next print uses the shipped file again.
5. Arabic text prints right-to-left with a real Arabic font (not boxes) in the PDF → checked by
   rendering the PDF page to an image and looking at it.

### Task 3.1: Vendor `report_py3o` and its runtime

**Files:**
- Create: `report_py3o/` (copy of OCA 19.0 at `8f62a3d`, unchanged) + `report_py3o/VENDOR.md`
- Create: `deploy/image/install-py3o.sh` (apt packages + pinned pip, `--no-install-recommends`,
  apt lists cleaned, `pip --break-system-packages`)
- Modify: `Dockerfile` (`USER root`, run the script, back to `USER odoo`, before `COPY`)
- Modify: `.github/workflows/ci.yml` (step "Runtime des documents (LibreOffice + py3o)" running the
  script before "Prerequis"; header comment: a push to main redeploys **staging**, fixing the stale
  line noted in HANDOFF §3)
- Modify: `.pylintrc` / ruff config only if the vendored code trips the lint (exclude
  `report_py3o/` like the other vendored modules)

- [ ] **Step 1:** Copy the module, write `VENDOR.md` (origin URL, branch, commit, date, licence AGPL-3, "unchanged").
- [ ] **Step 2:** Write the script; build the image locally (`docker build -t his-odoo:py3o .`).
      Expected: `soffice --version` prints LibreOffice 24.2; `python3 -c "import py3o.template, py3o.formats"` exits 0.
- [ ] **Step 3:** `-i report_py3o` on a copy of the local base with that image. Expected: installed, no `ERROR`, no `odoo.schema` line.
- [ ] **Step 4:** Lint replay (ruff, pylint on `MODULES`, gitleaks on the new files). Commit
      `[ADD] report_py3o (OCA) et son environnement LibreOffice`.

### Task 3.2: Module `his_report_templates`: trusted group, template screen, upload checks

**Files:**
- Create: `his_report_templates/` (`__manifest__.py` depends `report_py3o`, `his_access_base`;
  `security/` group + ACL; `models/ir_actions_report.py`; `wizards/his_template_upload.py`;
  `views/`; `i18n/fr.po`, `ar.po`; `README.md`; `tests/`)
- Create: `his_report_templates/report/template_check.odt` (a 1-page ODT with user fields
  `py3o.o.name`, `py3o.o.email`, and one Arabic paragraph in Amiri) and its `ir.actions.report`
  `report_template_check` (report_type `py3o`, model `res.partner`, filetype `pdf`, fallback = that file).
  Fields are `py3o.objects.<field>` (OCA's context has no `o`; ruling 3.2).
- Modify: `.github/workflows/ci.yml` (`MODULES` += `his_report_templates`)

**Interfaces (produced, used by PRs 5 and 8 and the HR PDFs work):**
- Group `his_report_templates.group_template_designer` (privilege under the HIS heading; implies
  `base.group_user` only). **No role** (review 3.2, Critical): the group runs code, so it joins
  `hr.job._his_groupes_sensibles()` and is given by hand in Settings, never by a post.
- On `ir.actions.report`: `his_template_source` Selection `[("default","Default file"),("custom","Uploaded")]`
  computed from `py3o_template_id`; `his_template_changed_by` / `his_template_changed_on`
  (related to the template's `write_uid` / `write_date`); `action_his_download_template()` →
  URL action returning the current ODT (uploaded, else the module's fallback file);
  `action_his_reset_template()` (designers only) → clears `py3o_template_id` and unlinks the
  orphan `py3o.template`.
- Wizard `his.template.upload` (`report_id`, `file` Binary, `filename`): `action_upload()`,
  designers only; refuses a file that is not an ODT (see constraints) or larger than 10 MB;
  creates or replaces the report's `py3o.template` (`filetype` `odt`), in sudo after the group check.
- `py3o.template` write/create/unlink only through the wizard. The vendored
  `access_py3o_template_admin` line (group `base.group_no_one`, which Odoo 19 gives to EVERY
  internal user) stays; a **global record rule** of this module blocks every direct change
  (ruling 3.2: an ACL edit would be undone by `-u report_py3o`). The test proves that
  Faculty Affairs, HR admins, plain users and designers outside the wizard hold no write.
- Action "Document Templates": `ir.actions.report` filtered on `report_type = 'py3o'`, list
  (name, model, source, changed by, changed on) with Download / Upload / Reset buttons; menu
  under Settings > Technical for designers; process PRs add their own menu entry filtered on
  their reports.

- [ ] **Step 1: Failing tests** (`tests/test_templates.py`):
  - `test_check_report_renders_odt_and_pdf`: render `report_template_check` for a partner named
    `"عبد القادر بن علي"` as ODT → `content.xml` contains that name; as PDF → bytes start with `%PDF`.
  - `test_designer_uploads_and_resets`: designer uploads a valid ODT → source `custom`, changed by
    = designer; reset → source `default`, the `py3o.template` is gone; next print still works.
  - `test_non_odt_refused` (a .docx, a zip without the ODT mimetype, an empty file, 11 MB) →
    `UserError`, no `py3o.template` created.
  - `test_only_designers_upload` (Faculty Affairs, HR admin `his_hr_dossier.group_hr_admin`, plain
    user: wizard → `AccessError`; `py3o.template.create` → `AccessError`).
  - `test_broken_expression_fails_readably`: designer uploads an ODT whose field is
    `py3o.o.no_such_field` → print raises an error whose message names the template; no attachment.
  - `test_download_returns_current_file` (default, then custom).
- [ ] **Step 2:** Run, expect FAIL. **Step 3:** Implement. **Step 4:** Run, expect PASS; grep the
      log for `odoo.schema` (expect none).
- [ ] **Step 5:** fr + ar translations; language test green. Render the screen (fr + ar) and the
      check PDF (page → PNG with `pdftoppm` in the image, then look at it: Arabic joined, right to left).
- [ ] **Step 6:** Commit `[ADD] his_report_templates : ecran des modeles LibreOffice et controles d'envoi`.

### Task 3.3: Ship PR 3

- [ ] **Step 1:** Full local CI replay **on the built image** (the CI step installs the runtime). Expected: green, ≥ 1822 tests.
- [ ] **Step 2:** `docs/HANDOFF.md`: modules table (`report_py3o`, `his_report_templates`), §1 image now carries
      LibreOffice (+~300 MB), §3 CI step, §7 trap "a .docx template carries no fields".
- [ ] **Step 3:** Push, PR, independent review, merge on green CI, memory-repo sync.
- [ ] **Step 4:** With the Director's OK: `odoo-upgrade his_report_templates --install` on staging; print the check
      report in French and Arabic from the screen; put the Template Designer role on the right post.

---

## PR 4 — Process 01: academic recruitment (`feature/hr-academic-01`)

Spec sections 5 (D4, Online Jobs, Q6), 6, 7.2 (applicant, need, sheet), 8.1, 12 (W6).
Written 2026-12-12; the Director asked for no pause, so the plan was executed without a plan
review. Inputs read for it: the Faculty Affairs file (`FALL 26 I INTERVIEWS` grid headers,
`DATA BASE CVs` header row and category counts, never a personal value).

### PR 4 constraints (in addition to the Global Constraints)

- **Staff recruitment (`his_hr_recruitment`) must not change behaviour** (anti-goal): its
  whole suite stays green; the only edit there is the booking hook of Task 4.4.
- **`website` is never pulled in by `his_hr_academic`.** Online Jobs lives in a new module
  `his_hr_academic_jobs` (depends `his_hr_academic`, `website_hr_recruitment`,
  `google_recaptcha`), installed on staging only with the Director's OK. The emailed
  application link works without it.
- A py3o report that shows a person's data carries `group_ids` (lesson of PR 3: template
  expressions read as sudo; `_render_py3o` checks the groups).
- Applicants: Faculty Affairs reads/writes **academic** applicants only, programme heads
  read them; both through a group `ir.rule` on `hr.applicant` with `his_is_academic = True`
  (HANDOFF trap 8: that rule is their whole read scope, which is what we want).
- Every transition writes `his.acad.step`; the Decisions tab is readable by the groups that
  act on the record (one `ir.rule` per `res_model`, ruling 2.9).
- W6 reads the Faculty Affairs sheet; **nothing is ever written to a Google Sheet** in this PR.

### PR 4 rulings (decided while planning)

- R4-1 Online Jobs in its own module (above) — a routine `-u` of `his_hr_academic` on staging
  must never install `website`.
- R4-2 Consent is a required box on the application page (Law 18-07): a refused teacher is not
  asked again; the refusal mail says how to withdraw the CV from the pool.
- R4-3 W6 keeps a row when both consent columns are `Yes` **or** Status is `Active` (Q6:
  "consent + active teachers"); Status `Excluded` is skipped. A skipped row's payload is
  replaced by `{"skipped": "<reason>"}` with its hash kept, so the personal data is not stored
  and the same row stays "unchanged" on the next run.
- R4-4 Teaching language = proficiency `بطلاقة` / `طلاقة` (fluent) only.
- R4-5 One common grid per interview (survey `survey_acad_interview`), answered by the Faculty
  Affairs user who books; the decision button is for Faculty Affairs and programme heads.
- R4-6 A default HR-03 teaching sheet ODT ships with the module (free fonts, our layout); Faculty
  Affairs replaces it from the template screen when they deliver HR-03.
- R4-7 W6 rows go on a shipped, unpublished academic job "Teachers – CV pool" (`job_acad_pool`).
- R4-8 Duplicates: on submission, an active academic applicant with the same linked person or
  the same normalised email is archived and logged `merged` towards the new one.
- R4-9 A need is `covered` when every need module is on a sent sheet of that need (checked when
  a sheet is sent); a `not_validated` applicant can be shortlisted again on another need.

### PR 4 rulings made while building (2026-12-12; reasons in the build ledger)

- R4-10 Faculty Affairs create and edit teaching calls through sudo on an allowlist (name,
  description, number, department, active): never the mail alias nor the interviewers.
- R4-11 A re-submission of the application form only merges applications still at the form
  stage; an old link of a merged application answers "already processed". `/jobs` never
  merges (its e-mail is not proven): Faculty Affairs merge by hand.
- R4-12 Booking needs the applicant shortlisted on a validated need. The common grid is
  rebound to whoever opens it while unfinished; Faculty Affairs read only the survey answers
  of academic applicants; no decision without the four scores.
- R4-13 Teaching sheets are created only by "Prepare" (sudo), on a validated or covered need,
  and sent in the teacher's language; a line never moves into a sent sheet.
- R4-14 W6 stores the row key as its SHA-256; the same key with another name goes to review;
  withdrawn consent erases the pool applicant, its decision lines and the person record the
  import created.
- R4-15 `his_hr_academic_jobs` pulls in `website`, which auto-installs `website_crm` and
  others: the public lead form stays closed (controller guard, survives `-u`), the core
  applicant form takes published staff jobs only, and Odoo's English sample job text is
  cleared (it broke the CI language test). Decided with the Director (2026-12-12, "fix
  everything now"): the public token pages of `his_hr_dossier`, `his_hr_lifecycle`,
  `his_hr_recruitment` and `his_hr_academic` become `website=True, multilang=False` routes
  (they returned 500 once `website` was installed), and the "Website" app is shown to website
  editors only.

### PR 4 Review Focus

1. A candidate opens the application link twice (two tabs) and submits both → one applicant,
   one set of wishes (the second submission replaces the first, no duplicate rows). Pinned in
   Task 4.2 (`test_second_submission_replaces_wishes`).
2. Two Faculty Affairs users book the same slot for two candidates → one booking, the other
   gets a clear message. Pinned in Task 4.4 (`test_same_slot_twice_refused`).
3. A staff applicant on a staff job never enters the academic track and vice versa. Pinned in
   Task 4.1 (`test_staff_applicant_untouched`, `test_academic_applicant_has_no_staff_step`).
4. A W6 row without consent leaves no personal data in Odoo. Pinned in Task 4.6
   (`test_row_without_consent_is_not_stored`).
5. A plain employee or a programme head prints a teaching sheet by URL → refused for the plain
   employee. Pinned in Task 4.5 (`test_sheet_print_needs_the_groups`).

### Task 4.1: Academic job and applicant track (`his_hr_academic`)

**Files:**
- Create: `his_hr_academic/models/hr_job.py`, `models/hr_applicant.py`, `models/his_acad_daypart.py`,
  `models/his_acad_wish.py`, `data/his_acad_daypart_data.xml`, `data/his_acad_job_data.xml`,
  `data/his_acad_mail_templates.xml` (form link), `views/hr_applicant_views.xml`, `views/hr_job_views.xml`,
  `tests/test_applicant.py`
- Modify: `__manifest__.py` (depends += `his_report_templates`), `security/ir.model.access.csv`,
  `security/his_hr_academic_rules.xml`, `views/menus.xml` (Recruitment: Teaching Calls, Applicants)

**Interfaces (produced):**
- `hr.job.his_academic` Boolean "Academic Recruitment"; `his_hr_academic.job_acad_pool` (academic, unpublished).
- `hr.applicant`: `his_is_academic` (related `job_id.his_academic`, stored), `his_acad_state` Selection
  `[cv_registered, form_sent, in_pool, shortlisted, interview_scheduled, validated, not_validated, sheet_sent]`
  (labels: "CV Registered", "Form Sent", "In the CV Pool", "Shortlisted", "Interview Scheduled", "Validated",
  "Not Validated", "Teaching Sheet Sent"; fr from spec 8.1), `his_acad_faculty_id` (his.faculty),
  `his_acad_specialty_id`, `his_acad_grade` (selection = his.person `rang_academique` values),
  `his_acad_wish_ids` (O2m `his.acad.wish`: `applicant_id`, `sequence` 1..6, `module_id`), `his_acad_wishes_text`
  (Text, free wishes when no catalogue match), `his_acad_daypart_ids` (M2m `his.acad.daypart`), `his_acad_teach_ar/fr/en`
  (Boolean), `his_acad_form_on` (Datetime). Consent reuses `his_pool_consent`; the link reuses `his_token`.
- `his.acad.daypart` (`name`, `weekday` sat..thu, `period` morning/afternoon), 12 seeded records `daypart_<day>_<period>`.
- `hr.applicant._his_acad_start()`: on create of an academic applicant: `cv_registered`, step "CV registered", then
  unless context `his_acad_form_filled`: `_his_send_link("his_hr_academic.mail_template_acad_form")` and `form_sent`.
- Field guard: `his_acad_state`, `his_acad_form_on` join `PROTECTED` (write only in sudo by the buttons).
- Inherits `his.acad.steps.mixin` on `hr.applicant` (Decisions tab on the academic form only).

- [ ] Step 1: failing tests `test_applicant.py`: `test_academic_applicant_gets_form_link` (state `form_sent`, token set,
  one mail whose body contains `/his/acad/application/<token>`, steps "CV registered" + "Form sent");
  `test_form_filled_context_skips_the_link` (context → `cv_registered`, no mail);
  `test_staff_applicant_untouched` (staff job: `his_state == "review"`, `his_acad_state` False);
  `test_academic_applicant_has_no_staff_step` (`his_state` False); `test_state_not_writable_by_hand`
  (Faculty Affairs writes `his_acad_state` → AccessError); `test_faculty_affairs_sees_only_academic_applicants`
  (with_user FA: search finds academic, not staff; create academic OK); `test_programme_head_reads_but_cannot_write`.
- [ ] Step 2: run, expect FAIL. Step 3: implement. Step 4: PASS + `his_hr_recruitment` suite unchanged green;
  grep `odoo.schema`.
- [ ] Step 5: fr + ar. Commit `[ADD] RH academique 01 : piste academique des candidatures et lien du formulaire`.

### Task 4.2: Academic application page (emailed link)

**Files:** Create `his_hr_academic/controllers/application.py`, `views/application_templates.xml`,
`tests/test_application.py` (TransactionCase for the model method, HttpCase for the page).

**Interfaces:**
- Consumes 4.1. Produces `hr.applicant._his_acad_submit_form(values: dict) -> list[str]` (error keys, empty = OK):
  keys `faculty_id`, `specialty_id`, `grade`, `module_ids` (ordered list ≤ 6, unique), `wishes_text`,
  `daypart_ids` (≥ 1), `teach_ar/fr/en`, `consent` (must be true), `phone`. On success: writes the fields,
  replaces the wishes, `his_pool_consent = True`, `his_acad_form_on = now`, identity via
  `self._his_link_person()` (staff helper; a suggestion is left for a human), duplicate merge (R4-8),
  state `in_pool`, step "Form received". Allowed from `cv_registered` / `form_sent` / `in_pool` (re-submission).
- Routes: GET/POST `/his/acad/application/<token>` (auth public, csrf on POST); modes invalid / expired / form / done.
  Template `his_hr_academic.application_form` (body only, reused by Task 4.7) + page `application_page`
  (`web.frontend_layout`, HIS navy/teal, sharp corners, `dir` from the language, fr/ar/en).
- [ ] Step 1: failing tests: `test_submission_puts_applicant_in_pool` (wishes in rank order, dayparts, languages, consent,
  state, step); `test_consent_is_required` (error `consent`, state unchanged); `test_more_than_six_modules_refused`;
  `test_second_submission_replaces_wishes`; `test_duplicate_is_merged` (older archived, step `merged`);
  `test_identity_suggestion_is_left_for_a_human` (existing person same email → `his_staff_suggested_person_id`, no new person);
  HttpCase `test_page_shows_form_and_accepts_post`, `test_expired_link_page`.
- [ ] Steps 2-4 as above. Step 5: fr + ar; **render the page fr + ar (1440 and 390)**. Commit.

### Task 4.3: Teaching needs and shortlist (`his.acad.need`)

**Files:** Create `models/his_acad_need.py`, `views/his_acad_need_views.xml`, `tests/test_need.py`; modify ACL, rules, menus.

**Interfaces:**
- `his.acad.need` (`mail.thread`, `his.acad.steps.mixin`): `name` (sequence `NEED/2027/0001`), `semester_id`, `faculty_id`,
  `specialty_id`, `module_ids`, `skills`, `qualifications` (Text), `requester_id` (res.users, default user),
  `applicant_ids` (M2m hr.applicant, academic), `state` `[draft, submitted, proposed, validated, refused, covered, cancelled]`
  ("Draft", "Submitted", "List Proposed", "List Validated", "List Refused", "Covered", "Cancelled").
- Buttons: `action_submit()` (pedagogy, draft→submitted); `action_open_pool()` (FA: act_window on academic applicants
  in `in_pool`/`not_validated`, domain on faculty OR wished module in need modules, context `his_acad_need_id`);
  `hr.applicant.action_his_acad_shortlist()` (FA, list action, needs context need) → applicant `shortlisted`, added to the need;
  `action_propose()` (FA, submitted|refused → proposed, ≥ 1 applicant); `action_validate()` (pedagogy, proposed→validated);
  `action_refuse(reason)` and `action_cancel(reason)` through `his.acad.reason.wizard` (`_his_reason_methods`).
- ACL: pedagogy create/read/write; FA read/write; ir.rule: both read `his.acad.step` lines of `his.acad.need` and of
  academic `hr.applicant`.
- [ ] Step 1: failing tests per transition and role: `test_need_flow_submit_propose_validate`; `test_refuse_needs_reason_and_back_to_proposal`;
  `test_cancel_needs_reason`; `test_only_programme_head_submits_and_validates`; `test_only_faculty_affairs_shortlists_and_proposes`;
  `test_pool_action_filters_on_faculty_and_modules`; `test_propose_without_applicant_refused`; `test_steps_visible_to_both_groups`.
- [ ] Steps 2-5 (fr + ar, render list/form fr + ar). Commit.

### Task 4.4: Interview booking, common grid and decision

**Files:** Modify `his_hr_recruitment/models/his_hr_interview_slot.py` (`_his_book` calls `applicant._his_on_booked(slot)`;
staff body moved unchanged to `hr.applicant._his_on_booked` in `his_hr_recruitment/models/hr_applicant.py`).
Create in `his_hr_academic`: `models/his_hr_interview_slot.py` (job domain: staff or academic), `wizards/his_acad_book_wizard.py`,
`data/survey_acad_interview.xml`, mail templates (invitation, refusal), `tests/test_interview.py`.

**Interfaces:**
- `hr.applicant._his_on_booked(slot)` (staff: unchanged behaviour; academic override: `interview_scheduled`, invitation mail,
  calendar attendees = slot interviewers + need requester, grid answer created for the booking user in `his_acad_grid_input_id`,
  to-do to the programme head, step "Interview scheduled").
- Wizard `his.acad.book.wizard` (`applicant_id`, `slot_id` free future slots of the applicant's job): `action_book()` (FA) →
  `slot._his_book(applicant)`; False → UserError "This time was just taken".
- Survey `survey_acad_interview`: Attendance (On time / Late / Online), Teaching style, Behaviour and ego, Class management,
  Expertise (numerical 0–10 each), Micro-teaching (text), Remark (text). `hr.applicant.his_acad_score` (Integer, stored when the
  decision is taken) = sum of the four scores (out of 40).
- `action_his_acad_validate()` and `action_his_acad_reject(reason)` (FA or pedagogy; grid must be `done`; reject → `not_validated`,
  refusal mail R4-2). No-show (`slot.action_no_show`) on an academic applicant → back to `shortlisted`.
- [ ] Step 1: failing tests: `test_booking_schedules_interview` (state, event attendees, grid created, mail, to-do);
  `test_same_slot_twice_refused`; `test_decision_needs_finished_grid`; `test_reject_needs_reason_and_mails`; `test_score_is_the_sum`;
  `test_no_show_goes_back_to_shortlisted`; `test_reminder_day_before_reaches_academic_interview`; `test_staff_booking_unchanged` (staff applicant: `his_state` interview, staff grids);
  `test_only_faculty_affairs_books`.
- [ ] Steps 2-5 (run the WHOLE `his_hr_recruitment` suite too). Commit.

### Task 4.5: Teaching sheet (draft → sent) and need coverage

**Files:** Create `models/his_acad_sheet.py` (+ line), `views/his_acad_sheet_views.xml`, `report/acad_sheet.xml`,
`report/acad_sheet.odt` (generator script kept in the ledger dir), mail template, `tests/test_sheet.py`.

**Interfaces:**
- `his.acad.sheet` (`mail.thread`, steps mixin): `name`, `person_id` (his.person, required at send), `applicant_id`, `need_id`,
  `semester_id`, `source` `[classroom_recruitment, flp, renewal, speakers]` (default classroom_recruitment),
  `state` `[draft, sent]` ("To Complete", "Sent"), `line_ids`. Line: `module_id`, `group_id`, `mode`
  (`classroom, enhanced, live, flipped, digital`), `hours_lecture/td/tp` (weekly), `weeks`, `planned_hours` (computed),
  `daypart_ids`.
- `hr.applicant.action_his_acad_prepare_sheet()` (validated applicant, FA or pedagogy): one draft sheet, lines = need modules
  ∩ wishes (else need modules), hours and weeks from the module, mode classroom.
- `his.acad.sheet.action_send()` (pedagogy or FA, ≥ 1 line, person linked else UserError naming the identity step): PDF from
  `report_acad_sheet` (py3o, pdf, `group_ids` = FA + pedagogy) attached and mailed to the applicant, applicant `sheet_sent`,
  FA to-do, step, need covered check (R4-9).
- [ ] Step 1: failing tests: `test_prepare_sheet_prefills_from_need_and_wishes`; `test_send_mails_pdf_and_moves_applicant`;
  `test_send_needs_a_line_and_a_person`; `test_need_covered_when_all_modules_sent`; `test_sheet_print_needs_the_groups`;
  `test_planned_hours`.
- [ ] Steps 2-5 (render the PDF fr + ar and look). Commit.

### Task 4.6: W6 — CV pool import (one-off)

**Files:** Modify `models/his_acad_import.py` (handler `_his_apply_cv_pool`), create `deploy/n8n/w6-cv-pool.json` + README section,
`tests/test_cv_pool.py`.

**Interfaces:** row `key` = lower-case personal email, else professional email, else `name:<Full Name (FR)>|<Phone>` (computed in
n8n; documented). `data` = the sheet columns by header name (`DATA BASE CVs`). Handler: R4-3 eligibility; creates or updates one
academic applicant on `job_acad_pool` with context `his_acad_form_filled` (no mail), state `in_pool`; maps Faculty (his.faculty code),
rank (Arabic label → code: أستاذ التعليم العالي/استاذ التعليم العالي PROF, محاضر "أ" MCA, محاضر "ب" MCB, مساعد "أ" MAA, مساعد "ب" MAB,
دكتور متخرج / طالب دكتوراه PHD, معين/مستخلف/متربص/مؤقت VAC, else empty), availability ("Saturday 08:30-12:30 | …" → dayparts: morning
if start < 12:30, afternoon if end > 12:30), languages (R4-4), HIS Specialty/Modules → catalogue by code or exact name, the rest in
`his_acad_wishes_text`; consent `his_pool_consent` = both consent columns `Yes`.
- [ ] Step 1: failing tests: `test_consented_row_creates_pool_applicant`; `test_active_teacher_without_consent_is_imported`;
  `test_row_without_consent_is_not_stored` (payload replaced, no applicant, re-send = unchanged); `test_excluded_is_skipped`;
  `test_same_row_twice_is_one_applicant`; `test_availability_and_language_mapping`; `test_rank_mapping`.
- [ ] Steps 2-5. n8n workflow built from the export but **run only after the Director's OK** (it reads the live Faculty Affairs sheet,
  read only). Commit.

### Task 4.7: Online Jobs (`his_hr_academic_jobs`)

**Files:** Create module `his_hr_academic_jobs` (manifest depends `his_hr_academic`, `website_hr_recruitment`, `google_recaptcha`;
`controllers/jobs.py`; `views/templates.xml`; `i18n`; `README.md`; `tests/test_jobs.py`); modify `ci.yml` MODULES.

**Interfaces:** `/jobs/apply/<job>` for an academic job renders `his_hr_academic.application_form` inside the website layout with
name, email, phone, CV upload (PDF/DOCX ≤ 5 MB) and reCAPTCHA; POST `/his/acad/jobs/apply/<job>` creates the applicant with context
`his_acad_form_filled`, attaches the CV, then `_his_acad_submit_form`; staff jobs keep the core page.
- [ ] Step 1: failing tests (HttpCase): `test_academic_job_shows_academic_form`; `test_post_creates_pool_applicant_without_link_mail`;
  `test_staff_job_keeps_core_form`; `test_bad_cv_file_refused`.
- [ ] Steps 2-5 (render `/jobs` and the form fr + ar, 1440 and 390). Commit.

### Task 4.8: Ship PR 4

- [ ] Full local CI replay on the image (green, ≥ 1851 + new tests, no `odoo.schema`); lint replay.
- [x] HANDOFF (§2 modules, §5 state, §6 open items: HR-03 real template, W6 run, website theme), plan rulings.
- [ ] Ask the Director: push + PR (+ merge on green), then staging: `-u` happens automatically for `his_hr_academic`;
  `odoo-upgrade his_hr_academic_jobs --install` and the W6 run each need an explicit OK. HIS-MEMORY sync after each push.

---

## PR 5 — Process 02: contract and file (`feature/hr-academic-02`)

Spec sections 5 (D3, D5, Kinds, Speakers, Portal), 7.2 (`his.acad.contract`, `his.acad.batch`,
teacher file), 8.2, 11, 12 (W1, W1b). Written 2026-12-12; the Director asked for no pause, so
the plan is executed without a plan review. Inputs read for it: the FLP export's header row and
value counts of non-personal columns (`X`, `AE`–`BA`, `D`–`O`), and the two Campus+ Word models
in `HR Processes/Docs/` (text only, to rebuild HR-05 / HR-06 as ODT; the originals are never
committed).

### PR 5 constraints (in addition to the Global Constraints)

- **Pay is NOT built here** (PR 6): no pay run, no hours done, no payment status. Lines carry
  only the hourly rate and the planned amount the contract shows.
- **Every py3o report of this PR carries `group_ids`** (Faculty Affairs + Academic Affairs
  director): templates read as sudo, `_render_py3o` checks those groups (PR 3 fact).
- **Google Sheets:** W1 only reads (the live FLP sheet, and the HIS test copy). W1b writes only
  to the HIS test copy `1x5L8lWvW0eWOjhYHtXyDZmRFT6ZKHMMDNEetWs5zaxU` (title checked
  `FLP – TEST (HIS)`, fictional rows `C99-*`); for a live row it sends Odoo a **dry-run plan**
  (row, cell, old → new) and writes nothing. `his.acad.writeback` stays the record. No n8n run
  against a live sheet without the Director's OK.
- Contract dropdown values are the PR 2 constants (`his_acad_writeback.CONTRACT_VALUES`):
  HR-04 → `عقد التدريس`, HR-05 → `عقد التدريس بمنهجية الصف المعكوس`, HR-06 → `ملحق عقد التدريس`.
- Teachers are employees with a Vacataire version; **staff who teach keep their version and
  contract type** (the engagement lives on the sheet and the contract only).
- New public / portal pages: `website=True, multilang=False` (trap 19). New `hr.employee`
  fields carry `groups=`.
- HR-04 / HR-05 / HR-06 ship as **generated example ODTs** (our layout, Amiri / Carlito, built
  like the HR-03 default of PR 4 by a generator kept in the ledger dir); Faculty Affairs replace
  them from the template screen. The institution block comes from company fields; the signatory
  is the holder of the Academic Affairs director post; no person's name is hard-coded.

### PR 5 rulings (decided while planning)

- R5-1 A contract is created by Odoo when a teaching sheet is sent (classroom, renewal,
  speakers) and when an FLP row with an assigned teacher is applied. Kind: the teacher's first
  contract of the semester is the main one, HR-04 if it covers any in-presence line
  (classroom / enhanced / live), else HR-05; Flipped/Digital lines of a teacher who gets an
  HR-04 in the same step, and every later line, go on an HR-06 amendment whose `parent_id` is
  the main contract. One contract per (teacher, semester, kind, step); a line is covered by one
  contract only.
- R5-2 The employee is created at contract creation when the person has none (type
  `enseignant`, version Vacataire, dates = semester, company of the user); an existing employee
  (staff who teach, or a teacher from an earlier semester) keeps their version; a former
  vacataire gets a new Vacataire version dated to the semester start.
- R5-3 Rates live on the sheet line: `rate_family` from the mode (in-presence / flipped
  content; annex 02 = PR 6), `rate_domain` (teacher's department for in-presence, module rate
  domain for Flipped/Digital), `hourly_rate` computed by `his.acad.rate._his_hourly_rate`
  (grade = the person's `rang_academique`; Flipped ignores the grade, the seeded "any" row),
  overridable by Faculty Affairs while the covering contract is `created` or `checked`;
  `planned_amount` = rate × planned hours (× 1.3 for Flipped content: 30 % follow-up).
- R5-4 Annex 02 amendments (in-class part of a Flipped course) are created in PR 6 from the
  attendance; HR-06 already prints an "annex" label.
- R5-5 An FLP row is a **Flipped** line (the FLP sheet has no mode column); hours = `K` weekly
  lecture hours × `O` weeks; the module is the first code of `B` (the raw cell is kept on the
  line); an unknown code creates the module from the row (title `C`, faculty `D`, level `G`,
  unit `J`, hours `K/L/M`, weeks `O`, language `I`), searched with `active_test=False` and
  stripped. Blank `B` or blank `W` → the row is applied with a message and nothing created (a
  later edit re-applies it).
- R5-6 The FLP semester is the semester flagged **Receives FLP Rows** (one at a time); none →
  the row is in error with a message naming the flag.
- R5-7 The teacher (`W`, free Arabic text) is matched on the exact normalised name (spaces
  collapsed) against teacher persons' `name` and `nom_arabe`; none or several → `review`.
  Faculty Affairs pick the person in a dialog on the row; the choice is stored in
  `resolution` (`{"person_id": id}`) and reused by every later import of that `HIS_ID`.
- R5-8 An FLP row that changes (teacher, module or hours) after its contract is `generated`
  goes to `review` with the reason; the contract is never changed silently.
- R5-9 Write-back of the contract kind is queued when a contract that covers FLP lines reaches
  `generated` (one queue line per `HIS_ID`).
- R5-10 The `.docx` copy is rendered from the same report through an in-memory variant of the
  report (`report.new({"py3o_filetype": "docx"}, origin=report)`), so Faculty Affairs keep one
  template per document and OCA stays unchanged.
- R5-11 Teacher pieces are `his.hr.document.type` records flagged `his_academic` (stage
  hiring, contract type Vacataire): ID card, photo, diplomas, CV, bank details (RIB / cheque),
  employer authorisation. Faculty Affairs accept / reject those only (staff HR rules unchanged).
- R5-12 `documents` → `complete` automatically when every teacher piece of the employee is
  accepted; a file already complete from an earlier semester jumps from `sent` to `complete`.
- R5-13 Badge status on `hr.employee` (`his_badge_state`, groups: academic HR + IT + HR
  officer): photo accepted → to-do for the company's IT contact (`_his_hr_user("it")`) and
  `requested`; IT marks `ready`; Faculty Affairs mark `handed` at the convocation.
- R5-14 Teacher portal `/my/teaching`: controllers read in sudo after an ownership check on the
  logged-in partner (no portal ACL); a portal user is created and invited at `sent` when the
  teacher's partner has no user; staff who teach use their own login.
- R5-15 Signing: Faculty Affairs put `convened` contracts in a `his.acad.batch` (kind
  contracts, sent on); the director marks it returned (signed): every contract `signed`. No
  separation-of-duties pair (spec section 9).
- R5-16 Missing-piece reminders: a daily cron mails the teacher every 3 days while the
  contract is `documents` (at most 5 reminders, then a to-do for Faculty Affairs).

### PR 5 rulings made while building (2026-12-12; reasons in the build ledger)

- R5-17 Rates are plain fields set when the contract is created and frozen afterwards (a later
  grade or module change never rewrites a contract); the check takes the grid's rate for a line
  still at 0 and refuses a domain the grid does not know; no contract is generated at 0 DA.
- R5-18 A cancelled contract keeps its lines as history, takes its amendments with it, leaves its
  signing batch and supersedes its pending FLP write-back.
- R5-19 Contracts render in Arabic with labels computed in the render language; thousands are
  separated by a narrow no-break space (a plain space let bidi reorder the digit groups).
- R5-20 Programme heads lose read on contracts (pay data, no step in process 02).
- R5-21 Staff who teach have no teacher pieces (their file is HR's) and keep their own login in
  the portal; pieces are decided from the version in force at the semester start.
- R5-22 Faculty Affairs change only the file of a teacher piece (a new file is checked again);
  accept and reject go through the buttons; they read teacher persons only (to name the teacher
  of an FLP row).
- R5-23 The badge is marked ready by IT on the employee's public profile (IT has no employee
  access) and handed over from the contract.
- R5-24 The portal shows a contract once sent, serves only the generated PDF, and stores an
  upload under its own name after checking its signature and extension; the portal invitation
  waits in the mail queue when the mail server is down.
- R5-25 W1/W1b read Google by column letter through the Sheets API (the FLP header repeats
  names); the live sheet id is set at activation; W1 also reads the HIS test copy so its
  fictional rows reach Odoo.

### PR 5 Review Focus

1. The same sheet or FLP row arrives twice (n8n retry, double click) → one line, one contract.
   Pinned in Task 5.1 (`test_sheet_sent_twice_one_contract`) and Task 5.6
   (`test_flp_row_twice_one_line_one_contract`).
2. A teacher opens another teacher's contract or uploads to another teacher's piece by changing
   the id in the URL → 404, nothing stored. Pinned in Task 5.5
   (`test_portal_other_teacher_refused`).
3. A plain employee, a programme head or the teacher prints a contract by URL → refused.
   Pinned in Task 5.2 (`test_contract_print_needs_the_groups`).
4. An FLP row edited after its contract was generated → review, the contract untouched.
   Pinned in Task 5.6 (`test_flp_change_after_generation_goes_to_review`).
5. A salaried staff member who teaches → no second employee, version and contract type kept,
   still on the pay sheet. Pinned in Task 5.1 (`test_staff_who_teaches_keeps_version`).

### Task 5.1: Teaching contract: creation, kinds, employee, rates

**Files:** Create `his_hr_academic/models/his_acad_contract.py`, `views/his_acad_contract_views.xml`,
`tests/test_contract.py`; modify `models/his_acad_sheet.py` (rates on lines, call on send),
`data/his_acad_need_data.xml` (sequence `his.acad.contract`), ACL, rules, menus.

**Interfaces (produced):**
- `his.acad.contract` (`mail.thread`, `mail.activity.mixin`, steps mixin): `name` (sequence
  `CTR/2027/0001`), `person_id`, `employee_id`, `semester_id`, `kind`
  `[hr04, hr05, hr06]` ("Teaching Contract (HR-04)", "Campus+ Contract (HR-05)",
  "Amendment (HR-06)"), `parent_id` (main contract of an amendment), `line_ids` (O2m
  `his.acad.sheet.line.contract_id`), `total_amount`, `state` `[created, checked, generated,
  sent, documents, complete, convened, signing, signed, copies, notified, handed, cancelled]`
  (fr: Dossier créé, Informations vérifiées, Contrat généré, Contrat envoyé, Pièces en cours,
  Dossier complet, Convoqué, En signature, Signé, Exemplaires répartis, Enseignant notifié,
  Contrat remis, Annulé). Created only in sudo by `_his_from_lines`; `state` and links
  protected (buttons only).
- `@api.model his.acad.contract._his_from_lines(lines) -> recordset` (R5-1, R5-2): idempotent
  (lines already covered are skipped).
- `action_check()` (FA, created → checked, step "Information checked"); `action_cancel(reason)`
  (FA, any state before `signed`, through the reason dialog; frees its lines).
- Sheet line: `contract_id`, `rate_family`, `rate_domain`, `hourly_rate`, `planned_amount`,
  `flp_key` (HIS_ID, Task 5.6), `flp_course_ids` (raw cell); rate fields writable by FA while
  the contract is created/checked, everything else as in PR 4.
- `his.acad.sheet.action_send()` ends with `self.env["his.acad.contract"]._his_from_lines(sheet.line_ids)`.
- ACL: FA read/write, director read, pedagogy read; rules: steps of `his.acad.contract`
  readable by FA, director, pedagogy.

- [ ] Step 1: failing tests: `test_sent_sheet_creates_main_contract` (classroom → hr04, employee
  created with a Vacataire version over the semester, step "File created");
  `test_flipped_only_is_hr05`; `test_flipped_with_classroom_goes_on_amendment` (hr04 + hr06,
  parent set); `test_later_lines_are_an_amendment`; `test_sheet_sent_twice_one_contract`;
  `test_staff_who_teaches_keeps_version` (CDI employee: no new employee, contract type kept,
  `his_is_vacataire` False); `test_line_rates` (classroom MCA in MI = 3,600; Flipped INFO =
  4,850 × hours × 1.3); `test_rate_override_only_before_generation`; `test_check_and_cancel_by_role`
  (FA only; cancel needs a reason; pedagogy / plain refused).
- [ ] Steps 2-5: FAIL → implement → PASS + `odoo.schema` grep → fr + ar, render list/form fr + ar.
  Commit `[ADD] RH academique 02 : contrat d'enseignement, nature et salarie vacataire`.

### Task 5.2: Contract documents HR-04 / HR-05 / HR-06

**Files:** Create `his_hr_academic/report/acad_contract.xml` + `acad_contract_hr04.odt`,
`acad_contract_hr05.odt`, `acad_contract_hr06.odt` (generator `make_contract_odt.py` in the
ledger dir), `models/res_company.py`, `tests/test_contract_docs.py`; modify
`his_report_templates/models/ir_actions_report.py` (+ test), company form view, `menus.xml`
(Document Templates for FA filtered on academic reports; read ACL on `ir.actions.report`).

**Interfaces:**
- `res.company`: `his_accreditation_number` (Char), `his_accreditation_date` (Date),
  `his_name_ar`, `his_address_ar` (Char) — shown on the company form.
- `ir.actions.report._his_render_py3o_as(report_ref, res_ids, filetype) -> bytes` in
  `his_report_templates` (same access check as `_render_py3o`, R5-10).
- Contract computed labels for the templates: `teacher_name`, `grade_label`, `home_university`
  (person `specialite`'s neighbour: new person-free Char on the contract, editable at `created`),
  `specialty_label`, `semester_label`, `season_ar`, `academic_year`, `parent_date`,
  `signatory_name` (first active employee whose job carries `role_acad_director`, else empty),
  `company_*` labels, line `amount_label`.
- `action_generate()` (FA, checked → generated): renders the kind's report as PDF and DOCX,
  attaches both named `<kind>_<teacher>_<semester>`, step; if lines carry `flp_key`, queues
  `his.acad.writeback._his_queue(key, "contract", CONTRACT_VALUE[kind])` (R5-9).
- Reports `report_acad_contract_hr04/05/06` (py3o, pdf, `group_ids` = FA + director).

- [ ] Step 1: failing tests: `test_render_as_docx` (his_report_templates: docx bytes are a zip
  with `word/document.xml`); `test_generate_attaches_pdf_and_docx`;
  `test_generated_odt_shows_the_fields` (render as odt: teacher name, module, amount, company
  accreditation, signatory); `test_contract_print_needs_the_groups` (plain, pedagogy, teacher
  portal user → AccessError); `test_generate_queues_contract_writeback` (FLP line → one pending
  line with the HR-05 value; classroom → none); `test_amendment_cites_main_contract_date`.
- [ ] Steps 2-5: render the three PDFs and look (Arabic RTL, joined). Commit
  `[ADD] RH academique 02 : contrats HR-04, HR-05 et avenant HR-06 (modeles d'exemple)`.

### Task 5.3: Teacher file: send, pieces, badge, convocation

**Files:** Create `models/his_hr_document.py` (inherit), `models/hr_employee.py`,
`data/his_acad_document_types.xml`, `data/his_acad_contract_mail.xml`, cron data,
`tests/test_contract_file.py`; modify contract model/views, ACL, rules.

**Interfaces:**
- `his.hr.document.type.his_academic` Boolean; six seeded types (R5-11).
- `his.hr.document`: FA may read / accept / reject documents whose type is `his_academic`
  (rule + override of `action_accept`), and accepting the photo triggers the badge (R5-13).
- `hr.employee.his_badge_state` Selection `[none, requested, ready, handed, disabled]`
  (groups FA + `his_hr_dossier.group_hr_it` + `hr.group_hr_user`); `action_his_badge_ready()`
  (IT), `action_his_badge_handed()` (FA).
- `action_send()` (FA, generated → sent → `documents` or `complete`): portal user + invitation
  (R5-14), missing teacher pieces created as `missing` documents, mail with the PDF and the list
  of pieces; `_his_check_complete()` (R5-12) called on accept; cron
  `_cron_his_acad_piece_reminders` (R5-16); `action_convene()` (FA, complete → convened).

- [ ] Step 1: failing tests: `test_send_invites_teacher_and_lists_pieces`;
  `test_complete_when_all_pieces_accepted`; `test_file_complete_from_earlier_semester_skips`;
  `test_faculty_affairs_checks_teacher_pieces_only` (FA accepts a teacher piece, refused on a
  staff piece); `test_photo_accepted_asks_it_for_badge`; `test_badge_by_role`;
  `test_reminders_every_three_days_then_todo`; `test_convene_needs_complete`.
- [ ] Steps 2-5. Commit `[ADD] RH academique 02 : dossier enseignant, pieces, badge, convocation`.

### Task 5.4: Signing batch, copies, notification, handover

**Files:** Create `models/his_acad_batch.py`, `views/his_acad_batch_views.xml`,
`tests/test_contract_signing.py`; modify contract model/views, mail data, ACL, rules.

**Interfaces:**
- `his.acad.batch` (`mail.thread`, steps mixin): `name`, `kind` `[contracts]` (attestations
  in PR 8), `contract_ids`, `sent_on`, `returned_on`, `state` `[draft, sent, returned]`
  ("Draft", "With the Director", "Returned").
- `his.acad.contract.action_add_to_batch()` (FA, list action on convened contracts → the open
  draft batch, else a new one); `batch.action_send()` (FA: contracts `signing`, `sent_on`);
  `batch.action_return()` (director: contracts `signed`, `returned_on`, `date_signed`).
- `action_copies()` (FA, signed → copies: `copy_ministry`, `copy_teacher`, `copy_file` all ticked);
  `action_notify()` (FA, copies → notified: mail "signed contract available", portal link);
  `action_handed()` (FA, notified → handed: `his.hr.acknowledgement` in paper mode with the
  scan, `handed_on`).

- [ ] Step 1: failing tests: `test_batch_flow_signs_contracts`; `test_only_director_returns`;
  `test_copies_need_three_ticks`; `test_notify_mails_teacher`; `test_handed_records_paper_ack`;
  `test_wrong_state_transitions_refused`.
- [ ] Steps 2-5. Commit `[ADD] RH academique 02 : signature par lot, exemplaires, remise`.

### Task 5.5: Teacher portal `/my/teaching`

**Files:** Create `controllers/portal.py`, `views/portal_templates.xml`, `tests/test_portal.py`;
modify manifest (depends `portal`).

**Interfaces:** `/my/teaching` (sheets with lines, contracts with state and PDF link, pieces with
state and upload form); `/my/teaching/contract/<id>/pdf`; POST `/my/teaching/piece/<id>`
(PDF / JPEG / PNG ≤ 5 MB, signature checked, missing or rejected pieces only → `uploaded`,
FA to-do). Home card on `/my` with the count of pieces to send.

- [ ] Step 1: failing tests (HttpCase): `test_portal_lists_own_sheets_contracts_pieces`;
  `test_portal_upload_marks_uploaded`; `test_portal_other_teacher_refused`;
  `test_portal_bad_file_refused`; `test_portal_contract_pdf_only_when_generated`.
- [ ] Steps 2-5: render `/my/teaching` fr + ar, 1440 + 390. Commit
  `[ADD] RH academique 02 : portail enseignant (fiches, contrats, pieces)`.

### Task 5.6: W1 FLP read and W1b contract write-back (dry run on the live sheet)

**Files:** Modify `models/his_acad_import.py` (`_his_apply_flp`), `models/his_acad_writeback.py`
(`report_plan`), semester flag; create `wizards/his_acad_resolve_wizard.py` + view,
`deploy/n8n/w1_flp_read.json`, `deploy/n8n/w1b_flp_writeback.json`, README sections,
`tests/test_flp.py`.

**Interfaces:**
- `his.academic.semester.his_flp_current` Boolean "Receives FLP Rows" (one at a time).
- `_his_apply_flp()` (R5-5..R5-8): row data = the sheet columns by letter (`B`, `C`, `D`, `G`,
  `I`, `J`, `K`, `L`, `M`, `O`, `W`, `X`, `AC`) as n8n reads them; creates / updates one FLP
  sheet (`source` flp, sent) per teacher and semester, one line per `HIS_ID`, then
  `_his_from_lines`.
- `his.acad.resolve.wizard` (`import_id`, `person_id`): FA picks the teacher of a `review` FLP
  row → `resolution`, re-applied.
- `his.acad.writeback.report_plan(plans: list[dict]) -> int` (integration only): each
  `{"id", "cell", "old", "new"}` stored on the pending line (`plan_cell`, `plan_old`,
  `plan_on`); the line stays `pending`.
- n8n: W1 every 15 min reads the FLP tab (live and test copy, read-only nodes), batches of 50 to
  `his.acad.import/submit` source `flp`; W1b every 15 min (never overlapping): `pending` →
  rows found in the test copy are written (`X`) and confirmed; rows found in the live sheet get
  a plan through `report_plan`; the only write node is hard-wired to the test copy id.

- [ ] Step 1: failing tests: `test_flp_row_creates_flipped_line_and_contract`;
  `test_flp_row_twice_one_line_one_contract`; `test_unknown_teacher_goes_to_review_then_resolution_reused`;
  `test_unknown_module_is_created`; `test_no_flp_semester_is_an_error`;
  `test_flp_change_after_generation_goes_to_review`; `test_blank_teacher_creates_nothing`;
  `test_report_plan_keeps_line_pending`; `test_report_plan_refused_without_integration_group`.
- [ ] Steps 2-5. Check the exports: `grep -c` of write nodes = 1 and its sheet id = the test copy.
  Commit `[ADD] RH academique 02 : W1 lecture FLP et W1b reecriture (essai a blanc sur la feuille vive)`.

### Task 5.7: Ship PR 5

- [ ] Full local CI replay on `his-odoo:py3o` (green, ≥ 1946 + new tests, no `odoo.schema`); lint replay.
- [ ] HANDOFF (§5 state, §6 open items: real HR-04 template, W1 / W1b runs, mirror-sheet
  question), plan rulings made while building.
- [ ] Ask the Director: push + PR (+ merge on green), staging `-u`, the W1 / W1b runs (live sheet
  = read + dry run), and whether a separate HIS-owned sheet should mirror the values.
  HIS-MEMORY sync after each push.

---

## PR 6 — Process 03: service done and pay (`feature/hr-academic-03`)

Spec sections 5 (Q2, Annex 02, Go-live), 7.2 (`his.acad.pay.run`, `his.acad.mission`), 8.3, 10,
12 (W3). Written 2026-12-13. Inputs read for it (read only, no personal data kept): the header
rows and value counts of the Registrar tab `FALL 26 I COURSES TRACKING` (sheet `REGISTRAR 26-27`,
id `1rIA4atXmXpt8aU9XiQQsIYXQleZuPRK64NtGcJK6nqo`, 329 course rows: Classroom 214, Digital 44,
Enhanced 42, Live 23, Flipped 6; key method + group + module + teacher unique on every row) and
of the FLP columns `AE`–`BB`.

**Registrar columns** (header on row 3, data from row 4): `A` teaching method, `B` group code
(`L1-MI-G1-FR`), `C` module **title** (not a code), `D` teacher (free Arabic text), `K`/`L`/`M`
weekly lecture / TD / TP hours, `DW` `%` = (cells with ✓ + cells with Recup) ÷ planned sessions
(24 or 12, typed inside each row's formula), `DY` teacher absences = `COUNTIF("*ab*")`.
**FLP columns added to W1:** `AL` annex 01 all stages done (TRUE/FALSE), `AR` annex 02 in-class
hours, `AX` annex 02 all stages done (TRUE/FALSE).

### PR 6 constraints (in addition to the Global Constraints)

- **Decided by the Director 2026-12-12/13:** pay at the end of the semester from the Registrar's
  progress % and absence count only; Odoo never parses day codes. The three rules HR has not
  answered ship as **editable defaults** (company settings, Academic HR > Configuration):
  an absence costs one session (`his_acad_absence_hours` = 1.5 h × the line's hourly rate);
  progress under 100 % **holds the line for review** (`his_acad_short_progress` = `hold`, other
  value `pro_rata`); annex 02 hours = the amendment's planned hours (FLP `AR`). Changing a
  default is a setting, never code.
- **Google Sheets:** W3 only reads the Registrar sheet. Payment status goes to the FLP sheet
  through the existing W1b only (`payment_a1` → `AO`, `payment_a2` → `BA`, values
  `his_acad_writeback.PAYMENT_VALUES`): written to the HIS test copy, **dry-run plan** for live
  rows. No new write node anywhere.
- **Every py3o report of this PR carries `group_ids`** (Faculty Affairs + Academic Finance).
  Pay amounts are `groups=` fields (`PAY_GROUPS` + the new Finance group).
- n8n workflows send **one batch at a time** (Loop Over Items, as W6 since PR #128).
- No new module: everything lives in `his_hr_academic` (CI `MODULES` unchanged).

### PR 6 rulings (decided while planning)

- R6-1 Finance gets its own group `his_hr_academic.group_acad_finance` ("Academic Pay –
  Finance") and a service role `role_acad_finance` given to the Finance posts; it does **not**
  depend on `his_purchase_finance` (no purchase/account dependency for academic HR). Finance
  reads pay runs at `sent_finance`, sets line payment status, nothing else.
- R6-2 W3 row key = `<tab>|<A>|<B>|<C>|<D>` (spaces collapsed, lower case). The semester comes
  from the tab: `his.academic.semester.his_acad_attendance_tab` (Char, e.g.
  `FALL 26 I COURSES TRACKING`); an unknown tab → `error` naming the field.
- R6-3 The teacher of a Registrar row is matched like an FLP row (R5-7, same function, same
  review + "Choose the Teacher" dialog, choice kept per key). The sheet line = the teacher's
  line of that semester whose mode = `A` (lower case), module title = `C` (case and spaces
  aside; module code also accepted) and group code = `B` when the line has a group. `Flipped`
  rows feed the **annex 02** line; `Digital` rows are applied with the message "Digital is paid
  from the FLP milestones" and change nothing. No line → `review` "No teaching line for this
  row"; Faculty Affairs then enter the attendance on the pay line by hand.
- R6-4 Attendance on the sheet line: `att_progress` (Float, 0.71 for `71%`, blank = not set),
  `att_absences` (Integer), `att_import_id`. A newer import overwrites them until the line's
  pay run reaches `table`; after that a changed row goes to `review`.
- R6-5 Annex 02: an FLP row with `AR` > 0 gives a second sheet line on the same `HIS_ID`
  (`flp_annex` = `02`, mode flipped, `rate_family` `flipped_inclass`, hours `AR` as one week of
  `AR` lecture hours), covered by an HR-06 amendment through `_his_from_lines` (R5-1). The
  first line gets `flp_annex` = `01`; the FLP line search becomes `(flp_key, flp_annex)`. `AR`
  changed after the amendment is generated → `review` (R5-8). `AL` / `AX` are stored on the
  matching line as `flp_done` at any time (pay data, never a contract change).
- R6-6 Pay run `his.acad.pay.run`: one per (company, semester), opened by Faculty Affairs. Its
  lines are built from every sheet line covered by a contract in `signed`, `copies`, `notified`
  or `handed`, plus confirmed missions and flat fees. Rules per line (`_his_compute`):
  - in-presence and annex 02: progress `p` and absences `n` required (missing → gap
    "Attendance missing"); `p` ≥ 1 → hours due = planned hours (above 100 % is not paid: no
    extra without Faculty Affairs); `p` < 1 → `hold`: gap "Progress under 100 %", hours due =
    planned hours, or `pro_rata`: hours due = planned × `p`, no gap; deducted hours =
    `n` × `his_acad_absence_hours`; amount = max(0, hours due − deducted) × hourly rate.
  - annex 01 (Flipped/Digital content): amount = the line's planned amount when `flp_done`,
    else gap "Annex 01 not completed".
  - mission and flat lines: amount as entered (R6-8, R6-9).
  A gap line is `justified` by Faculty Affairs (reason required; the amount may be changed
  with the reason) or `returned` (reason required; to-do for the programme heads of the line's
  faculty, the run goes to `correction`); recompute clears lines whose data changed.
- R6-7 Run states: `collecting` → `computed` (no gap) or `gaps` → `correction` / `justified`
  → `table` → `attached` → `sent_finance`. Every button writes a `his.acad.step`.
- R6-8 Missions `his.acad.mission`: QA enter and confirm (teacher, semester, kind, role,
  domain group `mi_st` / `eco` / `shs_dsp`, count). Amount = `his.acad.mission.rate`
  (seeded from spec 10, editable by Faculty Affairs): supervision = hourly fee × hours of the
  domain group × count; jury examiner = flat fee × count. Rates seeded: internship report
  1,000; PFE 1,200; licence dissertation 1,200; "1275" licence 1,500; master dissertation
  1,500; "1275" master 1,700 DA/h, hours 12 / 10 / 8 (MI-ST / ECO / SHS-DSP) for the first
  four and 15 / 15 / 15 for the master kinds; jury examiner 2,300 (licence) / 2,500 (master)
  per jury. Faculty Affairs confirm the formula (spec 10): until then these are defaults.
- R6-9 Flat fees are pay lines Faculty Affairs add on the run (`kind` flat, `flat_kind`
  `specialty_head` 120,000 / `module_lead` 8,000 / `other`, amount prefilled, editable).
- R6-10 Pay table: PDF through py3o (`acad_pay_table.odt`, editable on the template screen,
  `group_ids` FA + Finance) and an **xlsx built with `xlsxwriter`** (shipped with Odoo; py3o
  has no xlsx): one row per line (teacher, matricule, grade, module / mission, kind, hours due,
  deducted, rate, amount), totals per teacher. Both attached to the run.
- R6-11 `attached`: for every teacher of the run, the accepted pieces ID card
  (`doc_type_acad_id_card`) and bank details (`doc_type_acad_bank`), plus the company's
  Moustachir agreement (`res.company.his_acad_moustachir_agreement`, Binary), are linked to the
  run; a missing piece lists the teachers and refuses. Staff who teach (R5-21) are skipped.
- R6-12 `sent_finance`: dated, a to-do for every user of `group_acad_finance` of the company.
  Finance set each line's `payment_state` (`not_started` → `ongoing` → `paid`) with buttons;
  an FLP line queues `payment_a1` / `payment_a2` with the Arabic value (`_his_queue`).
- R6-13 Portal `/my/teaching` shows each sent contract's payment status (worst of its lines),
  never amounts of another teacher; staff who teach see the same on their own login.
- R6-14 The PR 2 import tests that used `registrar_attendance` as a source without handler move
  to `registrar_catalogue` (handler in PR 7), same intent.

### PR 6 Review Focus

1. A Registrar row arrives twice, or with a changed `%` after the pay table → one attendance,
   and after `table` a review, never a silent change of a paid amount. Pinned in Task 6.2
   (`test_attendance_twice_one_record`) and Task 6.5 (`test_attendance_change_after_table_goes_to_review`).
2. Progress blank, `#DIV/0!` or `120%` in the sheet → "Attendance missing" gap / capped at the
   planned hours, never a crash or extra pay. Pinned in Task 6.2 (`test_attendance_odd_values`)
   and Task 6.3 (`test_progress_over_100_not_paid_extra`).
3. More absences than hours due → amount 0, never negative. Pinned in Task 6.3
   (`test_absences_never_make_a_negative_amount`).
4. A teacher, a programme head or a plain employee reads a pay run, a pay line amount or the
   pay table by URL → refused; Finance sees runs only from `sent_finance`. Pinned in Task 6.5
   (`test_pay_table_print_needs_the_groups`) and Task 6.3 (`test_pay_access_by_role`).
5. Two Finance users mark the same line paid, or Finance pays a line of a run not sent → one
   write-back value, refused before `sent_finance`. Pinned in Task 6.5
   (`test_payment_state_only_after_sent_finance`, `test_paid_twice_one_writeback`).

### Task 6.1: Settings, Finance group, semester tab, annex 02 lines from the FLP sheet

**Files:** Modify `models/res_company.py`, `models/his_academic_semester.py`,
`models/his_acad_sheet.py` (`flp_annex`, `flp_done`, `rate_family` + `flipped_inclass`,
attendance fields), `models/his_acad_import.py` (`_his_apply_flp`), `security/*` (group, role
in `data/his_acad_roles.xml`, ACL), `deploy/n8n/w1_flp_read.json` (letters + `AL AR AX`),
`tests/test_import.py` (R6-14); create `tests/test_pay_settings.py`; extend `tests/test_flp.py`.

**Interfaces:**
- `res.company.his_acad_absence_hours` Float default 1.5; `his_acad_short_progress`
  Selection `[("hold","Hold for review"),("pro_rata","Pay pro rata")]` default `hold`;
  `his_acad_moustachir_agreement` Binary + `_filename`; shown in Settings > Companies, teaching
  contracts tab, `groups` FA.
- `his.academic.semester.his_acad_attendance_tab` Char "Registrar Attendance Tab".
- `his.acad.sheet.line`: `flp_annex` Selection `[("01","Annex 01"),("02","Annex 02")]`,
  `flp_done` Boolean, `att_progress` Float, `att_absences` Integer, `att_import_id`
  Many2one `his.acad.import` (all readonly, `groups` = PAY_GROUPS for the att fields).
- `group_acad_finance`, `role_acad_finance` (sensitive: no; given through the post).

- [ ] Step 1: failing tests: `test_pay_settings_defaults` (1.5, `hold`);
  `test_finance_group_sees_no_sheet_or_contract`; `test_flp_row_with_in_class_hours_gives_annex_02_amendment`
  (`AR` = 6 → second line `flp_annex` 02, `planned_hours` 6, `rate_family` flipped_inclass,
  rate = the grid's `flipped_inclass` row of the module's domain, on an HR-06 whose parent is
  the HR-05); `test_flp_row_twice_with_annex_02_one_each`; `test_flp_done_flags_stored_without_review`
  (`AL` TRUE after `generated` → `flp_done`, row `applied`); `test_annex_02_hours_changed_after_generation_goes_to_review`.
- [ ] Step 2: run them (`t.sh "" "/his_hr_academic"`): FAIL.
- [ ] Step 3: implement; W1 export letters gain `AL`, `AR`, `AX` (the code node only; the read
  nodes stay GET). R6-14 test move.
- [ ] Step 4: tests PASS, whole module green; fr + ar terms.
- [ ] Step 5: commit `[ADD] RH academique 03 : reglages de paie, groupe Finance, annexe 02 depuis la feuille FLP`.

### Task 6.2: W3 Registrar attendance import

**Files:** Modify `models/his_acad_import.py` (`_his_apply_registrar_attendance`, teacher
matching shared with FLP as `_his_teacher_person(name)`), `wizards/his_acad_resolve_wizard.py`
(accept this source); create `deploy/n8n/w3_registrar_attendance.json` + README section,
`tests/test_attendance.py`.

**Interfaces:**
- Payload = `{"tab", "A", "B", "C", "D", "DW", "DY"}` as text. `_his_apply_registrar_attendance()`
  per R6-2..R6-4; `_his_pct(text) -> float | None` (`"71%"` → 0.71, `""` / `#…` → None).
- W3 (n8n, daily 06:00 UTC, inactive until the Director's OK): Sheets API `values.get`
  `'<tab>'!A4:DZ1000` (tab set at activation, read-only node), code node keeps rows with `C`
  and `D`, key per R6-2, batches of 50, Loop Over Items, POST `submit` source
  `registrar_attendance`, error workflow W0.

- [ ] Step 1: failing tests: `test_attendance_lands_on_the_matching_line` (progress 0.71,
  absences 1); `test_attendance_twice_one_record`; `test_flipped_row_feeds_annex_02_line`;
  `test_digital_row_changes_nothing`; `test_unknown_tab_is_an_error`;
  `test_no_line_goes_to_review`; `test_unknown_teacher_review_and_choice_reused`;
  `test_attendance_odd_values` (`""`, `#DIV/0!` → progress unset, `120%` → 1.2 stored).
  (The R6-4 guard "after `table` → review" needs the pay run: Task 6.5.)
- [ ] Steps 2-4 (FAIL, implement, PASS). Check the export: no write node (`grep -c` of
  non-GET Google calls = 0), loop node present.
- [ ] Step 5: commit `[ADD] RH academique 03 : W3 import des presences du Registrar`.

### Task 6.3: Pay run, rules and gaps

**Files:** Create `models/his_acad_pay.py` (`his.acad.pay.run`, `his.acad.pay.line`), views
`views/his_acad_pay_views.xml`, menu, ACL + record rules (company, Finance from
`sent_finance`), reason wizard reuse; `tests/test_pay_run.py`.

**Interfaces:**
- `his.acad.pay.run`: `name` (sequence `PAY/<semester>/<n>`), `company_id`, `semester_id`,
  `state` (R6-7 keys, French labels from spec 8.3), `line_ids`, `table_pdf_id` / `table_xlsx_id`
  (ir.attachment), `sent_on` Date. `_one_run_per_semester` unique (company, semester).
- `his.acad.pay.line`: `run_id`, `person_id`, `employee_id`, `sheet_line_id`, `contract_id`,
  `mission_id`, `kind` `[teaching, annex01, annex02, mission, flat]`, `flat_kind`,
  `planned_hours`, `progress`, `absences`, `hours_due`, `hours_deducted`, `hourly_rate`,
  `amount`, `gap` Boolean, `gap_reason`, `gap_state` `[open, justified, returned]`,
  `justification`, `payment_state` `[not_started, ongoing, paid]`; amounts `groups` =
  PAY_GROUPS + Finance.
- `action_his_collect()` (FA, `collecting`: build / refresh lines, R6-6), `action_his_compute()`
  (→ `computed` or `gaps`), `his.acad.pay.line.action_his_justify(reason, amount=None)`,
  `action_his_return(reason)` (→ run `correction`, to-do programme heads of the line's faculty).

- [ ] Step 1: failing tests: `test_full_progress_pays_planned_hours_minus_absences`
  (24 h planned, p 1, n 2, rate 3,600 → (24 − 3) × 3,600 = 75,600);
  `test_short_progress_holds_the_line` (`hold`: gap, amount on planned hours);
  `test_short_progress_pro_rata_setting` (p 0.75 → 18 h, no gap);
  `test_progress_over_100_not_paid_extra`; `test_absences_never_make_a_negative_amount`;
  `test_missing_attendance_is_a_gap`; `test_annex_01_paid_when_done_else_gap`;
  `test_only_signed_contracts_are_collected` (`created` / `cancelled` left out);
  `test_justify_needs_a_reason_and_clears_the_gap`; `test_return_sends_run_to_correction`;
  `test_one_run_per_semester`; `test_every_transition_logs_a_step`;
  `test_pay_access_by_role` (FA all; Finance nothing before `sent_finance`; programme head,
  QA, director, plain employee, integration: no pay amount).
- [ ] Steps 2-5. Commit `[ADD] RH academique 03 : campagne de paie, regles et ecarts`.

### Task 6.4: Missions and flat fees

**Files:** Create `models/his_acad_mission.py` (`his.acad.mission`, `his.acad.mission.rate`),
`data/his_acad_mission_rate_data.xml` (R6-8, `noupdate`), views + menu (QA: missions; FA:
mission rates), `tests/test_mission.py`; modify `models/his_acad_pay.py` (collect confirmed
missions; flat lines).

**Interfaces:**
- `his.acad.mission`: `person_id`, `semester_id`, `kind`
  `[internship_report, pfe, licence_dissertation, licence_1275, master_dissertation, master_1275, jury_licence, jury_master]`,
  `role` `[supervisor, jury_president, examiner]`, `domain_group` `[mi_st, eco, shs_dsp]`,
  `count` Integer > 0, `state` `[draft, confirmed]`, `amount` computed (`groups` pay).
  `action_his_confirm()` QA only.
- `his.acad.mission.rate`: `kind`, `domain_group` (blank for jury kinds), `fee`, `hours`
  (0 for jury kinds); `_his_amount(kind, domain_group, count) -> float`.

- [ ] Step 1: failing tests: `test_pfe_mi_st_amount` (1,200 × 12 × 2 = 28,800);
  `test_master_kind_uses_15_hours`; `test_jury_master_is_flat` (2,500 × 3 = 7,500);
  `test_only_quality_confirms`; `test_confirmed_missions_join_the_run`;
  `test_flat_fee_prefilled_and_editable` (specialty head 120,000).
- [ ] Steps 2-5. Commit `[ADD] RH academique 03 : missions d'encadrement et forfaits`.

### Task 6.5: Pay table, pieces, Finance and payment write-back

**Files:** Create `report/acad_pay_table.xml` + `report/acad_pay_table.odt` (generated example,
same generator family as HR-03), xlsx builder in `models/his_acad_pay.py`; modify the run
(`action_his_table`, `action_his_attach`, `action_his_send_finance`, line payment buttons),
`tests/test_pay_table.py`.

**Interfaces:**
- `action_his_table()` (`computed` / `justified` → `table`): renders PDF (py3o) + xlsx
  (`xlsxwriter`, sheet "Pay", columns per R6-10), stores both, names
  `pay_table_<semester>.pdf|.xlsx`.
- `action_his_attach()` (→ `attached`, R6-11) raises `UserError` listing teachers with a
  missing piece.
- `action_his_send_finance()` (→ `sent_finance`, R6-12).
- `his.acad.pay.line.action_his_payment(state)` Finance only, run `sent_finance`; FLP lines
  queue `payment_a1` (annex 01) / `payment_a2` (annex 02) with `PAYMENT_VALUES[index]`.

- [ ] Step 1: failing tests: `test_attendance_change_after_table_goes_to_review` (R6-4 guard
  added to `_his_apply_registrar_attendance`: the line's pay line belongs to a run at `table` or
  later); `test_table_pdf_and_xlsx_attached` (xlsx opened with `openpyxl`
  or `zipfile`: header row and one row per line, totals); `test_pay_table_print_needs_the_groups`;
  `test_attach_refuses_missing_bank_details`; `test_attach_skips_staff_who_teach`;
  `test_send_finance_creates_finance_todo`; `test_payment_state_only_after_sent_finance`;
  `test_paid_flp_line_queues_ba_value`; `test_paid_twice_one_writeback`.
- [ ] Step 2-4. Render the PDF in Arabic and French and look at it (Amiri / Carlito embedded,
  digits not reordered), as in PR 5.
- [ ] Step 5: commit `[ADD] RH academique 03 : tableau de paie, pieces, Finances et statut de paiement`.

### Task 6.6: Portal payment status, screens, translations

**Files:** Modify `views/portal_templates.xml`, controllers, `views/menus.xml`, form/list views
of runs, lines, missions; `i18n/fr.po`, `i18n/ar.po`; `tests/test_portal.py`.

- [ ] Step 1: failing tests: `test_portal_shows_payment_status_not_amounts_of_others`;
  `test_portal_status_is_worst_of_lines`.
- [ ] Steps 2-4; render the run form (FA fr / ar) and the portal page (teacher ar) on the UI
  base and look at them (`shot.mjs`); the HR design system classes (`o_his_ui`), sharp corners.
- [ ] Step 5: commit `[ADD] RH academique 03 : statut de paiement au portail, ecrans et traductions`.

### Task 6.7: Ship PR 6

- [ ] Final independent review of the whole branch (access rules and money first); fix
  Critical / Important test-first.
- [ ] Full local CI replay on `his-odoo:py3o` (green, ≥ 1946 + new tests, no `odoo.schema`);
  lint replay; i18n export complete.
- [ ] HANDOFF (§5 state, §6 open items: the three HR answers as settings, mission formula to
  confirm, W3 run), README of `deploy/n8n` (W3 row, W1 new letters), plan rulings made while
  building.
- [ ] Push + PR + merge on green (approved 2026-12-09); staging auto `-u`; ask the Director
  before the first W3 run (Registrar sheet read only, semester tab set, W3 activated) and before
  re-importing W1 with the new letters. HIS-MEMORY sync after each push.

### PR 6 rulings made while building (2026-12-13; reasons in the build ledger)

- R6-15 Annex 02 lines always go on an HR-06 amendment of a live main contract; with no live main
  the FLP row goes to review (never a main contract made of in-class hours). Migration
  19.0.1.1.0 marks existing FLP lines `flp_annex = 01`.
- R6-16 Registrar rows: a line fed by another row, several matching lines, a line whose pay table
  exists -> review; progress outside 0–2 or absences not a whole non-negative number -> error;
  blank progress clears the line's attendance; review rows are re-applied at every W3 run;
  `last_seen` marks rows W3 still sends, and a line whose row stopped coming is a pay gap.
- R6-17 Pay runs move only through their buttons (state, semester, company, sent date protected);
  lines can be collected until the table; justify / return check the record rules first.
- R6-18 Faculty Affairs keep the pay settings through a dialog (they cannot edit the company);
  the Moustachir agreement is readable by Faculty Affairs and Finance only.
- R6-19 Pieces are copied onto the pay run (Finance cannot read the HR documents); only teachers
  on a Vacataire contract need them.
- R6-20 Flat fees > 0, removable until the table; mission rates never negative; a mission cannot
  be confirmed once its semester's pay table exists.
- R6-21 The xlsx keeps every text as text (no formula, no link); gap reasons, the run name and
  the menu are translated at display.
- R6-22 (final review) The pay table re-collects and recomputes first and stops on a new gap; it
  lists the contracts of the semester not signed yet; one pay line per teaching line and per
  mission in a run; the justify dialog takes a reason and, optionally, another amount; a line fed
  by two Registrar rows shows "Attendance missing"; W1 sends one batch at a time.

---

## PR 7 — Process 04: end of semester (`feature/hr-academic-04`)

Spec sections 5 (D6, Portal), 7.1, 7.2 (`his.acad.remark`, `his.acad.renewal`), 8.4, 12.2 (W2).
Written 2026-12-13. Inputs read for it (read only, header row and per-column counts only):
the Faculty Affairs sheet `FACULTY AFFAIRS 26-27` (id `1XlZqABMs1tWV7TnaeFIkVJTiHvaBF-uot_b522F0wu4`)
tabs `SPRING27 I Teachers Final Affiliation` (283 course rows) and `FALL 26 I Teachers Final
Affiliation`; the renewal form labels (HR-02) in the local copy of its `PROCESSUS` tab. The tabs
`SPRING 27 I RENEW ENGAGEMENT (Form)` and `Teacher Assessement 26-27` are empty.

**The catalogue tab is in the Faculty Affairs sheet, not the Registrar sheet** (spec 12.2 says
Registrar). Header row 1, data from row 2. Spring layout, the one W2 reads: `A` offer (New / …),
`B` season, `C` department code (MI, SEGC…), `D` level-specialty (`L1-MI`), `E` group code
(`L1-MI-G1-FR`), `F` module title, `G` module code (`MIN211N`), `H` unit (UEF…), `I` / `J` / `K`
weekly lecture / TD / TP hours, `L` weekly total, `M` semester total, `N` teaching method,
`O` coefficient, `P` credits; `Q`–`AM` teachers of past years, `AN`–`AT` availability (**never
sent**). The Fall tab has another layout and **no module code**: W2 does not read it (Fall 2026
comes with the go-live load, PR 9).

### PR 7 constraints (in addition to the Global Constraints)

- W2 only reads (Sheets API `values.get`, GET node); n8n sends columns `A`–`P` only. No write node.
- Renewal answers are entered in the teacher portal (`/my/teaching`), no Google Form, no token link.
- No new module: catalogue offering in `his_academic_base`, the rest in `his_hr_academic`.
- Every decision (continue, end, collect, archive, assign) writes a `his.acad.step`; ending a
  collaboration without a reason is refused.

### PR 7 rulings (decided while planning; R7-4, R7-6, R7-7, R7-9 need the Director)

- R7-1 W2 reads the Faculty Affairs tab named on the semester:
  `his.academic.semester.his_acad_catalogue_tab` (Char "Catalogue Tab", e.g.
  `SPRING27 I Teachers Final Affiliation`); unknown tab → `error` naming the field. Source key
  `registrar_catalogue` (exists since PR 2) is kept; label becomes "Catalogue (Faculty Affairs)".
- R7-2 Row key = `<tab>|<G>|<E>|<N>` (lower case, spaces collapsed). A cell `G` with several
  codes (split on `,` `/` `;` or spaces) gives one course per code, same title. Blank `G` or `E`
  → `review` "No module code" / "No group".
- R7-3 New `his.academic.course` (the offering, `his_academic_base`): semester, group, module,
  mode, weekly lecture / TD / TP hours, total hours, `import_key`, active. Unique
  (semester, group, module, mode). The module is upserted by code (title, faculty `C`, level,
  unit, hours, weeks = round(`M` ÷ `L`) when `L` > 0, from the row: the sheet is the authority);
  an archived module → `error`; the group by (name `E`, semester) with level and language from
  its code (`…-FR` → fr, `-AR` → ar, `-EN` → en). A course gone from the sheet stays; Faculty
  Affairs archive it by hand.
- R7-4 **Renewal survey content** (spec: continue, modules, availability): continue yes / no, up
  to 6 ranked modules of the catalogue (`MAX_WISHES`), half-day availability
  (`his.acad.daypart`), weekly hours available, free comment. The HR-02 Google form's identity,
  digital-skills and fee-expectation blocks are **not** asked (Odoo has them, or nobody uses them).
- R7-5 Survey opening: Faculty Affairs press "Open Renewal Survey" on the closing semester. It
  needs the semester's `renewal_deadline` and a **next semester** (the first one starting after
  this one ends; none → error "Create the next semester first"). One `his.acad.renewal` per
  person with a contract of the semester in `signed`, `copies`, `notified` or `handed` (staff who
  teach included), unique (person, semester): pressing again adds only the new teachers. Mail
  in the teacher's language with the deadline and `/my/teaching`; one reminder 3 days before the
  deadline (daily cron, `form_sent` only, once).
- R7-6 **Who decides** (10.2/11.1): a programme head, from `answered`, or from `form_sent` once
  the deadline is past (no answer). `continue` (optional condition text: then the "conditional
  continuation" mail) or `ended` (reason required). Mails: confirmation / conditional
  continuation / end of contract, teacher's language.
- R7-7 **Remarks** (9.1) are written by QA and Faculty Affairs, never edited or deleted (a
  correction is a new remark), and **read by programme heads** on the renewal (spec 8.4 shows
  the remark history at the decision). Teachers, Finance, IT, plain employees never read them.
- R7-8 Assignment (10.2): "Assign Modules" (programme head, `continue`) creates a **draft
  teaching sheet** (source `renewal`, next semester) with one line per wished module the head
  ticks (mode, hours from the next semester's course when there is one, else the module's),
  then `assigned`; the existing sheet → contract flow does the rest. Assignment table = the next
  semester's courses with "covered" (a non-cancelled sheet line of that semester with the same
  module, mode, and group when the line has one); "Create Needs for Uncovered" makes one draft
  `his.acad.need` per department (requester = the user); `his.academic.semester.his_acad_assignments_ready`
  (computed) when no active course is uncovered.
- R7-9 **End of collaboration** (11.1): `ended` → IT to-do "Disable the badge and access of …"
  (badge `disabled` by IT from the public profile, like "ready") → Faculty Affairs `collected`
  (file and contracts back) → `archived` with the archive box (Char, required); archiving waits
  for the badge to be `disabled` or `none`. The employee and the portal login are **kept**
  (attestations, PR 8, go through the portal).
- R7-10 `his.acad.wish` is reused for renewals: `applicant_id` no longer required, new
  `renewal_id`; a CHECK keeps exactly one of the two; unique (renewal, module).

### PR 7 Review Focus

1. A teacher opens or posts another teacher's renewal by id → 404. Pinned in Task 7.3
   (`test_portal_renewal_of_another_teacher_is_404`).
2. Answer after the deadline or after the decision → refused, page read only. Task 7.3
   (`test_answer_refused_after_deadline_or_decision`).
3. "Open Renewal Survey" pressed twice → no second renewal, no second mail. Task 7.3
   (`test_open_twice_no_duplicate`).
4. The same W2 row twice, or a changed title → one module, one course, updated, never a second.
   Task 7.2 (`test_catalogue_row_twice_one_course`, `test_changed_title_updates_module`).
5. Archived before IT disabled the badge, or a remark changed by RPC → refused. Task 7.5
   (`test_archive_waits_for_badge`), Task 7.1 (`test_remark_never_changes`).

### Task 7.1: Remarks

**Files:** Create `his_hr_academic/models/his_acad_remark.py`, `views/his_acad_remark_views.xml`
(list / form, menu Academic HR > Teachers > Remarks), `tests/test_remark.py`; modify
`security/ir.model.access.csv`, `security/his_hr_academic_rules.xml` (none needed if ACL suffices),
`models/__init__.py`, manifest.

**Interfaces:**
- `his.acad.remark`: `person_id` (his.person, required, teachers only), `semester_id`, `date`
  (default today), `author_id` (res.users, default user, readonly), `body` Text required.
  `create` by `group_acad_quality` / `group_acad_hr`; `write` / `unlink` refused to all but su.
  ACL read: quality, hr, pedagogy (R7-7).

- [ ] Step 1: failing tests: `test_quality_and_faculty_affairs_write_a_remark`;
  `test_remark_never_changes` (write / unlink by author → AccessError);
  `test_remark_read_by_role` (pedagogy reads; Finance, IT, plain employee, portal → AccessError).
- [ ] Step 2: run `t.sh "his_hr_academic" "/his_hr_academic:TestRemark"`: FAIL.
- [ ] Step 3: implement.
- [ ] Step 4: PASS.
- [ ] Step 5: commit `[ADD] RH academique 04 : remarques qualite`.

### Task 7.2: Catalogue offering and W2

**Files:** Create `his_academic_base/models/his_academic_course.py` (+ views, ACL, tests
`his_academic_base/tests/test_course.py`), `deploy/n8n/w2_catalogue.json` + README row,
`his_hr_academic/tests/test_catalogue_import.py`; modify `his_hr_academic/models/his_academic_semester.py`
(`his_acad_catalogue_tab`), `his_hr_academic/models/his_acad_import.py`
(`_his_apply_registrar_catalogue`, source label).

**Interfaces:**
- `his.academic.course` per R7-3; `_compute_display_name` = `<group> · <module code> · <mode>`.
- Payload = `{"tab", "A".."P"}` as text. `_his_apply_registrar_catalogue()` → `res_model`
  `his.academic.course`, `res_id` = first course.
- W2 (n8n, manual trigger, inactive): GET `'<tab>'!A2:P2000` `UNFORMATTED_VALUE`, code node
  keeps rows with `E` and `G`, key per R7-2, batches of 50, one batch at a time, POST `submit`
  source `registrar_catalogue`, error workflow W0.

- [ ] Step 1: failing tests: `test_course_unique_per_semester_group_module_mode`;
  `test_catalogue_row_creates_module_group_course` (MIN211N, L1-MI-G1-FR → level L1, lang fr,
  hours 3/2/0, weeks round(54/5) = 11, mode classroom); `test_catalogue_row_twice_one_course`;
  `test_changed_title_updates_module`; `test_several_codes_one_course_each`;
  `test_unknown_tab_is_an_error`; `test_unknown_department_or_method_is_an_error`;
  `test_archived_module_is_an_error`; `test_blank_code_goes_to_review`.
- [ ] Step 2: FAIL. Step 3: implement; export checked (no non-GET Google node, loop present).
- [ ] Step 4: PASS (both modules). Step 5: commit `[ADD] RH academique 04 : offre de cours et import W2 du catalogue`.

### Task 7.3: Renewal survey in the portal

**Files:** Create `models/his_acad_renewal.py`, `data/his_acad_renewal_mail.xml` (open, reminder,
cron), `tests/test_renewal.py`; modify `models/his_acad_wish.py` (R7-10),
`models/his_academic_semester.py` (`action_his_open_renewal`), `controllers/portal.py`
(`/my/teaching/renewal/<int:renewal_id>` GET + POST), `views/portal_templates.xml`.

**Interfaces:**
- `his.acad.renewal`: `name`, `person_id`, `employee_id`, `semester_id`, `next_semester_id`,
  `deadline` (related), `state` `[form_sent, answered, continue, ended, assigned, collected, archived]`
  (French labels spec 8.4), `continue_wish` Selection `[yes, no]`, `wish_ids`, `daypart_ids`,
  `weekly_hours` Integer, `comment`, `answered_on`, `condition`, `archive_box`, `sheet_id`,
  `remark_ids` (computed: the person's remarks, R7-7), `reminded` Boolean. Mixin
  `his.acad.steps.mixin`. `RENEWAL_PROTECTED` like `NEED_PROTECTED`.
- `his.academic.semester.action_his_open_renewal()` (FA) → count created; `_his_next_semester()`.
- `his.acad.renewal._his_portal_answer(values) -> list[str]` (errors), `_cron_his_acad_renewal_reminders()`.

- [ ] Step 1: failing tests: `test_open_creates_one_per_signed_teacher` (cancelled / created
  contracts left out, staff who teach in); `test_open_needs_deadline_and_next_semester`;
  `test_open_twice_no_duplicate`; `test_open_mails_in_teacher_language`;
  `test_reminder_once_three_days_before`; `test_portal_answer_stores_wishes_ranked`
  (HttpCase); `test_portal_renewal_of_another_teacher_is_404`;
  `test_answer_refused_after_deadline_or_decision`; `test_wish_needs_exactly_one_owner`.
- [ ] Steps 2-4. Step 5: commit `[ADD] RH academique 04 : enquete de renouvellement au portail`.

### Task 7.4: Decision, assignment and the assignment table

**Files:** Modify `models/his_acad_renewal.py`, `models/his_academic_semester.py`
(`his_acad_assignments_ready`, `action_his_create_uncovered_needs`), `his_academic_base` course
(`his_acad_covered` computed in `his_hr_academic`), views; create `tests/test_renewal_decision.py`.

**Interfaces:**
- `action_his_continue(condition=False)`, `action_his_end(reason)` (pedagogy; R7-6),
  `action_his_assign(module_ids)` (pedagogy, `continue` → `assigned`, returns the sheet action).
- `his.academic.course.his_acad_covered` Boolean (computed, not stored, searchable).

- [ ] Step 1: failing tests: `test_decision_by_programme_head_only`;
  `test_end_needs_a_reason`; `test_decide_without_answer_only_after_deadline`;
  `test_condition_sends_conditional_mail`; `test_assign_creates_draft_renewal_sheet`
  (next semester, lines from the ticked wishes, hours from the course);
  `test_course_covered_by_sheet_line`; `test_uncovered_make_one_draft_need_per_department`;
  `test_semester_ready_when_nothing_uncovered`; `test_every_decision_logs_a_step`.
- [ ] Steps 2-4. Step 5: commit `[ADD] RH academique 04 : decision, affectation et tableau des affectations`.

### Task 7.5: End of collaboration

**Files:** Modify `models/his_acad_renewal.py`, `models/hr_employee.py`
(`action_his_badge_disable` on employee and public profile, IT only), views; create
`tests/test_renewal_end.py`.

- [ ] Step 1: failing tests: `test_end_gives_it_a_todo`; `test_only_it_disables_the_badge`;
  `test_collect_then_archive_with_box` (box required); `test_archive_waits_for_badge`;
  `test_login_and_employee_kept_after_archive`.
- [ ] Steps 2-4. Step 5: commit `[ADD] RH academique 04 : fin de collaboration et archivage`.

### Task 7.6: Screens and translations

- [ ] Views: renewal list / kanban by state / form (answers, remark history, decision buttons,
  steps tab), semester form buttons and the assignment table, portal renewal card + form
  (`o_his_ui`, sharp corners). fr + ar for every new term (`i18n.sh` + `po.sh`), then **diff
  each po against main for removed msgids**.
- [ ] Render (FA fr, programme head ar, teacher portal ar and fr) with `shot.mjs` and look.
- [ ] Commit `[ADD] RH academique 04 : ecrans et traductions`.

### Task 7.7: Ship PR 7

- [ ] Final independent review of the whole branch (access first); fixes test-first.
- [ ] Full CI replay on its own database (`ci_replay.sh acad_ci7`), lint replay, no `odoo.schema`.
- [ ] HANDOFF §5 / §6, `deploy/n8n/README.md` (W2), plan rulings made while building.
- [ ] Push + PR + merge on green; staging auto `-u`; staging check (renewal opened in a
  rolled-back shell as FA, answered as a portal teacher, decided as a programme head);
  W2 import and its first run only with the Director's OK. HIS-MEMORY sync.

### PR 7 rulings made while building (2026-12-13; reasons in the build ledger)

- R7-11 (supersedes R7-3 "the sheet is the authority") W2 creates missing modules; an existing module is only
  filled where blank (never its faculty); a row that differs gets its course and goes to review; blank cells
  never zero a course's hours; `#…` or free text in `G` is an error / review; groups match without case.
- R7-12 Remarks: the author is always the writer; QA and Faculty Affairs pick the teacher through the names-only
  picker; remarks and renewals are searched and grouped by a stored teacher name (the readers have no right on
  persons).
- R7-13 Renewals: programme heads read the renewal decision log (step rule); a "no" keeps no module; opening
  after the deadline is refused and a late opening counts as the reminder; Faculty Affairs write only the
  archive box (locked once archived); the teacher's wishes change only through the portal.
- R7-14 Decisions: "Continue with a Condition" uses the reason dialog; a line of the assigned sheet takes
  group, mode and hours from the next semester's course only when the module has one course there; a line
  without a group covers a course only when it is the module's only one; "Needs for Unassigned Courses" skips
  modules already on an open need.
- R7-15 End of collaboration: the IT to-do and the badge check concern vacataires only (staff who teach keep
  their badge); a returning teacher's disabled badge is requested again; IT disable a badge only when one exists.
- R7-16 Found while building (PR 5 code): a returning vacataire's sheet sent by a programme head crashed (core
  `create_version` drops sudo): it runs as the superuser user; a renewal sheet is mailed to the teacher's own
  address; the semester name follows the reading language (cache).

## PR 8 — Process 05: attestations (`feature/hr-academic-05`)

Spec sections 5 (Portal), 7.2 (`his.acad.batch`, `his.acad.attestation`), 8.5, 11. Diagram
`RH_ACAD_TOBE_05_Attestations.drawio` (5.1, Δ1–Δ4). Written 2026-12-13.

Reuse, nothing rebuilt: the signing batch (`his.acad.batch`, kind `attestations` was planned in
PR 5), the steps mixin and reason dialog, `report_py3o` + `his_report_templates` (template screen),
`_his_portal_user()` / `_his_teacher_lang()` patterns of the contract, `/my/teaching`, the teacher
file (`his.hr.document`), and the employee and login that PR 7 keeps after an end of collaboration.

Default template HR-07 (`his_hr_academic/report/acad_attestation.odt`): **an example, not the
official text** (Director, 2026-12-13). Bilingual (French left, Arabic right, one signature), built
by `.superpowers/sdd/2026-12-11-hr-academic/odt/make_attestation_odt.py`; Faculty Affairs replace it
from the template screen. Fields: `name`, `company_name_fr/ar`, `company_address_fr/ar`,
`teacher_name_fr/ar`, `grade_label_fr/ar`, `period_label_fr/ar`, `total_hours_label`, `city_fr/ar`,
`date_label`, `signatory_fr/ar`; loops `line in objects.teaching_line_ids` (`semester_label`,
`module_label`, `group_label`, `mode_label`, `hours_label`) and, inside
`if objects.mission_line_ids`, `mission in objects.mission_line_ids` (`kind_label`, `role_label`,
`semester_label`, `count_label`).

### PR 8 constraints (in addition to the Global Constraints)

- No new module: everything in `his_hr_academic`.
- The report carries `group_ids` = Faculty Affairs + director (py3o renders as sudo, PR 3).
- Every transition writes a `his.acad.step`; "to complete" and "cancel" need a reason.
- An attestation never changes pay data: it reads sheet lines, pay lines and missions, writes none.
- Arabic text that holds a Latin year range wraps it in U+2066 … U+2069 (otherwise LibreOffice
  prints "2027-2026", checked on the render 2026-12-13).

### PR 8 rulings (decided while planning; R8-2, R8-3, R8-5, R8-7 need the Director)

- R8-1 One attestation per (teacher, academic year, company), unique among non-cancelled ones;
  sequence `ATT/%(year)s/0001`. States `generated` Générée, `to_complete` Encadrements à compléter,
  `checked` Vérifiée, `signing` En signature, `signed` Signée, `handed` Remise, `cancelled` Annulée.
- R8-2 **What is attested.** Teaching = the sheet lines of the person's contracts of that year and
  company in `signed`, `copies`, `notified` or `handed` (amendments included, cancelled left out).
  Missions = `his.acad.mission` `confirmed` of that year's semesters and company.
- R8-3 **Hours printed** = the line's `hours_due` on a pay line of a run sent to Finance when there
  is one (hours really done), else its planned hours. Total = sum of the printed hours.
- R8-4 Snapshot: generation writes `his.acad.attestation.line` rows (kind `teaching` / `mission`,
  semester, module, group, mode, hours, mission kind, role, count, `manual`). Later changes to
  sheets or missions do not move a generated attestation; **Regenerate** (from `generated` or
  `to_complete`) rebuilds the non-manual rows and the files.
- R8-5 **"Complete" (5.1, Δ2)**: Faculty Affairs add the missing supervision / jury rows by hand on
  the attestation (`manual`, kept on Regenerate). Not through `his.acad.mission`: that model is
  QA's pay input and refuses confirmations after the pay table, which a late PFE or jury would hit.
- R8-6 Generation: from the list (New: teacher, year, company → **Generate**) or the action
  **Generate Attestations** (wizard: year, company, teachers; empty = every teacher with a signed
  contract that year and no live attestation). A teacher with nothing to attest → refused by name.
  Archived employees and archived logins are found (`active_test=False`).
- R8-7 **Handover (Δ4)**: Faculty Affairs attach the scan of the signed attestation (required), press
  **Handed**: a `his.hr.document` of the new type "Teacher: teaching attestation" (`multiple`,
  not a teacher piece, `accepted`) is created on the employee with that scan; the teacher gets a
  mail in their language and downloads **the scan** from `/my/teaching` (login re-enabled through
  `_his_portal_user()` like the contract). Only `handed` attestations show in the portal.
- R8-8 Batch: `his.acad.batch.kind` gains `attestations`, with `attestation_ids` (One2many
  `batch_id`). Send: contracts need `convened`, attestations `checked` → `signing`; the director's
  to-do names the kind; Return: `signing` → `signed`, `date_signed` = return day. "Add to Batch"
  takes the open draft batch of the same kind.
- R8-9 Access: Faculty Affairs create / write through the buttons (protected fields like
  `BATCH_PROTECTED`), no unlink (cancel with a reason); the director reads; nobody else (programme
  heads, QA, Finance, IT, employees) reads attestations or their lines. Portal = sudo after an
  ownership check (404 otherwise).

### PR 8 Review Focus

1. A teacher downloads another teacher's attestation, or their own before `handed` → 404. Task 8.4
   (`test_portal_attestation_of_another_teacher_is_404`, `test_portal_hides_unhanded`).
2. Regenerate drops the rows Faculty Affairs added → never. Task 8.1 (`test_regenerate_keeps_manual_rows`).
3. Cancelled contracts / draft missions / another company's lines on the attestation → never. Task 8.1
   (`test_only_signed_contracts_and_confirmed_missions`).
4. A batch mixing contracts and attestations, or an attestation sent unchecked → refused. Task 8.3
   (`test_batch_kinds_do_not_mix`).
5. A programme head or plain employee printing the report by URL → refused. Task 8.2
   (`test_attestation_print_needs_the_groups`).

### Task 8.1: Attestation model, snapshot and generation wizard

**Files:** Create `his_hr_academic/models/his_acad_attestation.py`
(`his.acad.attestation`, `his.acad.attestation.line`), `wizards/his_acad_attestation_generate.py`,
`tests/test_attestation.py`; modify `models/__init__.py`, `wizards/__init__.py`,
`security/ir.model.access.csv`, `security/his_hr_academic_rules.xml` (company rule),
`data/` sequence, manifest; `his_access_base` `REFERENCE_PARTAGEE` only if a model is opened to
`base.group_user` (it is not).

**Interfaces:**
- `his.acad.attestation`: `name`, `person_id`, `employee_id` (computed stored, active_test off),
  `academic_year` Char, `company_id`, `state` (R8-1), `line_ids`, `teaching_line_ids` /
  `mission_line_ids` (computed filters), `batch_id`, `date_signed`, `pdf_id`, `signed_scan`
  Binary, `handed_on`, `document_id` (his.hr.document); mixin `his.acad.steps.mixin`.
- `action_generate()` / `action_regenerate()` → `_his_snapshot()` (R8-2..R8-4); files come in 8.2.
- `action_to_complete(reason)`, `action_check()`, `action_cancel(reason)` (+ `action_open_*`).
- Wizard `his.acad.attestation.generate`: `academic_year`, `company_id`, `person_ids` → `action_generate()`
  returns the list of created attestations.

- [ ] Step 1: failing tests: `test_snapshot_lines_of_signed_contracts_of_the_year`;
  `test_only_signed_contracts_and_confirmed_missions` (cancelled, created, other year, other company,
  draft mission out); `test_hours_from_pay_line_else_planned`; `test_regenerate_keeps_manual_rows`;
  `test_unique_live_attestation_per_teacher_year_company`; `test_nothing_to_attest_is_refused`;
  `test_archived_teacher_still_generates`; `test_to_complete_and_cancel_need_a_reason`;
  `test_wizard_generates_for_every_teacher_without_one`; `test_access_by_role`
  (FA create/write by buttons, director read, pedagogy / QA / Finance / employee → AccessError).
- [ ] Step 2: `t.sh "his_hr_academic" "/his_hr_academic:TestAttestation"`: FAIL.
- [ ] Step 3: implement. Step 4: PASS. Step 5: commit `[ADD] RH academique 05 : attestation et instantane`.

### Task 8.2: HR-07 document

**Files:** Create `report/acad_attestation.odt` (from `make_attestation_odt.py`),
`report/acad_attestation.xml` (report `report_acad_attestation`, `group_ids` FA + director,
`print_report_name` `'attestation_%s_%s' % (object.teacher_name_fr, object.academic_year)`),
`tests/test_attestation_docs.py`; modify `models/his_acad_attestation.py` (labels, files).

**Interfaces:** label fields of the template (see the PR header), computed in **both** languages
regardless of the render language (`with_context(lang=his_lang(env, "fr_FR"))` and `"ar_001"`),
`@api.depends_context("lang")` not needed since both are explicit; Arabic period wrapped per the
constraint. `_his_render_files()` → PDF + DOCX attachments, `pdf_id` set; called by generate and
regenerate.

- [ ] Step 1: failing tests: `test_generate_attaches_pdf_and_docx`;
  `test_generated_odt_shows_the_fields` (teacher fr + ar, module code, total hours, a mission row;
  no mission block when none); `test_arabic_year_is_isolated`; `test_attestation_print_needs_the_groups`;
  `test_faculty_affairs_downloads_the_attestation_template` (template screen).
- [ ] Steps 2-4. Render the real PDF with sample data and look (fr + ar). Step 5: commit
  `[ADD] RH academique 05 : document HR-07`.

### Task 8.3: Signing batch and handover

**Files:** Modify `models/his_acad_batch.py` (R8-8), `models/his_acad_attestation.py`
(`action_add_to_batch`, `action_handed`), `data/his_acad_document_types.xml` (type R8-7),
`data/his_acad_attestation_mail.xml` (handed mail fr / ar / en), `tests/test_attestation_batch.py`.

**Interfaces:** `his.acad.batch.attestation_ids`; `_his_items()` → the batch's records of its kind;
`his.acad.attestation.action_handed()` → `document_id`.

- [ ] Step 1: failing tests: `test_checked_attestations_go_to_the_director` (signing, director to-do);
  `test_batch_kinds_do_not_mix`; `test_return_signs_with_the_date`; `test_contract_batches_unchanged`
  (existing contract batch tests still pass untouched); `test_handed_needs_the_scan`;
  `test_handed_files_a_copy_in_the_employee_file`; `test_handed_mails_in_teacher_language`.
- [ ] Steps 2-4. Step 5: commit `[ADD] RH academique 05 : signature par lot et remise`.

### Task 8.4: Portal

**Files:** Modify `controllers/portal.py` (`/my/teaching/attestation/<int:attestation_id>/pdf`),
`views/portal_templates.xml` (attestations card on `/my/teaching`); test in `tests/test_portal.py`
(or a new `tests/test_attestation_portal.py`, HttpCase).

- [ ] Step 1: failing tests: `test_portal_lists_handed_attestations`;
  `test_portal_downloads_the_signed_scan`; `test_portal_attestation_of_another_teacher_is_404`;
  `test_portal_hides_unhanded`.
- [ ] Steps 2-4. Step 5: commit `[ADD] RH academique 05 : attestations au portail`.

### Task 8.5: Screens and translations

- [ ] Views: list / kanban by state / form (rows editable only for manual rows in `generated` /
  `to_complete`, buttons by state, steps tab), wizard, batch form shows the attestations tab, menu
  Academic HR > Teachers > Attestations (FA, director). `o_his_ui`, sharp corners.
- [ ] fr + ar for every new term (`i18n.sh` + `po.sh`), **diff each po against main for removed msgids**.
- [ ] Render (FA fr, director ar, teacher portal fr + ar) with `shot.mjs` and look. Commit
  `[ADD] RH academique 05 : ecrans et traductions`.

### Task 8.6: Ship PR 8

- [ ] Final independent review of the whole branch (access first); fixes test-first.
- [ ] Full CI replay on its own database (`ci_replay.sh acad_ci8`), lint replay, no `odoo.schema`.
- [ ] HANDOFF §5 / §6: PR 7 on staging (smoke 7/7), W2 run once (283 rows: 198 applied, 85 review,
  Spring 2027 created 05/02–30/06/2027 without renewal deadline), PR 8 state; plan rulings made
  while building.
- [ ] Push + PR + merge on green; staging auto `-u` (with the Director's OK); staging check in a
  rolled-back shell (generate → check → batch → signed → handed → portal). HIS-MEMORY sync.

### PR 8 rulings made while building (2026-12-13; reasons in the build ledger)

- R8-10 The generation wizard takes **one** teacher or none (= every teacher of the year without a live
  attestation): Faculty Affairs have no read on persons, which a many2many write needs. No draft state and no
  "New" button: the wizard is the only way in; it refuses a company outside the user's companies.
- R8-11 Hours printed once the pay table went to Finance = hours due − hours deducted (what was paid); Flipped
  content = lecture hours × weeks, as the contract prints and pays (annex 01 pay lines carry no hours).
- R8-12 A whole year generated at once is rendered by the cron "prepare the attestation files" (every 5 min,
  one commit per file); "Checked" is refused while the file is being prepared. One teacher is rendered at once.
- R8-13 Regenerate replaces only its own files (`pdf_id`, `docx_id`), never a file posted in the chatter.
- R8-14 The copy filed at the handover is the type "Teacher: teaching attestation", stage "contract": never
  asked at a hiring, not a teacher piece (Faculty Affairs keep the scan on the attestation).
- R8-15 Handover reopens the teacher's portal login through their latest contract; an archived internal login
  gets a chatter note and the paper, the handover is not blocked.
- R8-16 Screens: menu Academic HR > Attestations; generated rows are read only, the rows Faculty Affairs add
  live in their own tab "Added by Hand"; the Arabic signature line has no city; Arabic year ranges are
  isolated (PDF: U+2066/U+2069, mail: `dir="ltr"`).
