# Academic HR: real HIS templates — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Odoo prints the real HIS papers (HR-07 attestation on request, HR-04 contract with its
rules pages, HIS letterhead) and asks the real teacher pieces; pay below 100 % is pro rata.

**Architecture:** Process 05 is reworked in place in `his_hr_academic` (deletion-heavy: no
missions, no hours, no yearly bulk, no render cron). Templates stay generated `.odt` files built
by the workspace generators, plus one new post-processing script that adds the letterhead.
Pieces get a yearly flag on the academic document types.

**Tech Stack:** Odoo 19, OCA `report_py3o` (LibreOffice), Python generators writing ODF 1.3.

**Spec:** `docs/superpowers/specs/2026-12-14-hr-academic-real-templates-design.md` (read it
first; its "Builder's calls" 1-9 and "Past years" are binding).

## Global Constraints

- Version bump `his_hr_academic` 19.0.1.1.0 → **19.0.1.2.0**; migrations in `migrations/19.0.1.2.0/`.
- Never a real person's name in code, tests, fixtures, samples or rendered files (fictional
  names only; the director's name comes from the post holder).
- Source strings in ENGLISH, `i18n/fr.po` and `i18n/ar.po` complete (`i18n.sh` + `po.sh` with a
  new `ar_91.json` / `fr_91.json`; after po.sh diff the po against main for removed msgids).
- Every report printing teacher data keeps its `group_ids`.
- Latin digits/years inside Arabic text are wrapped in U+2066 … U+2069 (`LTR_START`/`LTR_END`).
- Sharp UI: no new rounded controls (`rounded-0` on alerts).
- Tests: `t.sh "his_hr_academic" "<tags>"` (installs; `-u` does nothing on acad_ci); full CI
  replay `ci_replay.sh <own db name>` before the PR; grep the logs for `odoo.schema`.
- Workspace tools: `.superpowers/sdd/2026-12-11-hr-academic/` (generators in `odt/`); ledger
  `progress.md` gets a "PR 10 start" section, one line per task, review and ruling.

## Review Focus

1. A teacher who only taught before Odoo: the wizard must still create an (empty) attestation
   so Faculty Affairs can add past years by hand; Checked refuses an attestation with no row.
2. Two groups of the same module, level, specialty and year → one printed row; an FLP line with
   no group takes the module's level and specialty (and merges with its annex 02 line).
3. A semester not ended yet is not attested; Regenerate after its end adds it.
4. A returning teacher's yearly piece accepted on 31 May 2026 does not count for 2026-2027;
   on 1 June 2026 it does; sending the contract opens a fresh request for it.
5. A teacher asks again while an attestation is live → refused with a clear message; after
   "handed" (or "cancelled") a new request works.

## Amendments from the plan review (Fable 5.2, 2026-12-14) — binding, they override the tasks

- **A1 (C1) Task 4:** edit `data/his_acad_document_types.xml` too (new names, CV `active=False`,
  authorisation `his_acad_yearly` + `multiple`, the two new types with the vacataire
  `contract_type_ids`); `post-migrate.py` only brings existing bases in line.
- **A2 (C2) Task 1:** the handover mail is `noupdate="1"`: `pre-migrate.py` deletes its
  `mail_template` row and `ir_model_data` entry so `-u` recreates it; its body uses
  `object.teacher_name` (no `teacher_name_fr`, no year). Test: hand over as a fr and an ar teacher.
- **A3 (C3) Task 1:** `report/acad_attestation.xml` `print_report_name` →
  `'attestation_%s' % (object.name or '').replace('/', '-')`; `pre-migrate.py` resets
  `ir_act_report_xml.print_report_name` to that en_US value. Test evaluates it as a fr user.
- **A4 (I1) Task 1:** the attestation test mixins sign on a past semester (`cls.last_year`),
  set the employee `birthday` and the person `nom_arabe`; tests freeze time where the "ended"
  rule matters (they must not flip after 2027-06-30).
- **A5 (I2) Task 4:** `action_send` creates a yearly request only when the employee has no
  document of that type in `missing` / `uploaded` / `rejected`. Test: two contracts of the same
  year → one pending request.
- **A6 (I3) Task 4:** rewrite `test_contract_file.py:155-168` (2027-2028 contract no longer
  complete from last year's yearly pieces); an accepted yearly document with empty
  `checked_on` does not count.
- **A7 (I4) Task 6:** the upgrade check runs from a base on **main's** module (19.0.1.1.0) after
  all tasks: types renamed en/fr/ar, yearly + multiple set, CV archived, new types present,
  companies on `pro_rata`, cron gone, mail and report name render in fr, a new attestation
  generates (old NOT NULL columns dropped). Task 1 Step 5 stays as an early check.
- **A8 (I5) Task 2:** open the rendered **Word** copy. If the letterhead is lost or wrong, the
  Word copy ships without it (the signed paper is the PDF) and HANDOFF says so.
- **A9 (I6) Task 6:** HANDOFF + staging deploy step: list reports with a custom
  `py3o_template_id` on attestation/contract/sheet; an uploaded HR-07 reading removed fields
  must be removed before the deploy (ask the user).
- **A10 (I7) Task 4:** only the authorisation and the rank decision are yearly; the social
  security card is not (asserted in `test_real_pieces_list`).
- **Minors:** pre-migrate cancel also sets `batch_id = NULL`; file names replace `/`; Task 5 also
  changes `wizards/his_acad_pay_settings.py:41` fallback, `test_pay_settings.py:12`,
  `test_pay_run.py:56` (`hold` explicit), and HANDOFF flags the double-counted absence; drop
  `test_reminder_cron_rechecks_completeness` unless it fails first; Task 3 assertions match
  fixed article text as written in the template (digits not isolated there);
  `add_letterhead.py` asserts the first `<text:p>` is outside tables and not a py3o link, and
  keeps `parent-style-name`; HANDOFF says the generators live in the git-excluded workspace;
  the portal pieces list shows pending documents plus the latest accepted one per type.

---

### Task 1: Attestation on request (model, wizard, screens, mail, portal, migration)

**Files:**
- Modify: `his_hr_academic/models/his_acad_attestation.py`
- Modify: `his_hr_academic/wizards/his_acad_attestation_generate.py`
- Modify: `his_hr_academic/views/his_acad_attestation_views.xml`, `views/portal_templates.xml`
- Modify: `his_hr_academic/data/his_acad_attestation_mail.xml`
- Delete: `his_hr_academic/data/his_acad_attestation_cron.xml` (and its manifest line)
- Modify: `his_hr_academic/__manifest__.py` (version 19.0.1.2.0)
- Create: `his_hr_academic/migrations/19.0.1.2.0/pre-migrate.py`
- Test: rewrite `tests/test_attestation.py`; adapt `test_attestation_batch.py`,
  `test_attestation_portal.py` (drop `academic_year` from their helpers)

**Interfaces:**
- Produces (Task 2 prints them):
  - `his.acad.attestation`: `birth_date = fields.Date()`; `birth_date_label` (Char,
    `dd/mm/yyyy` or `NO_DATE`); keeps `teacher_name_ar`, `grade_label_ar`, `date_label`,
    `signatory_ar`; removes `academic_year`, `mission_line_ids`, `teaching_line_ids`,
    `total_hours`, `files_pending` and every `*_fr` / company / period label.
  - `his.acad.attestation.line`: `text_module`, `text_level`, `text_year` (Char, hand rows);
    computed `module_label`, `level_label`, `year_label` (Char).
- Consumes: `SIGNED_CONTRACT_STATES`, `his_acad_director`, `NO_DATE`, `LTR_START`/`LTR_END`.

- [ ] **Step 1: Write the failing tests** in `tests/test_attestation.py` (fictional persons;
  semesters: 2025-2026 spring ended 2026-06-30, 2026-2027 fall ending 2027-02-04; freeze
  "today" with `freeze_time("2026-11-15")` where the running semester matters):
  - `test_rows_from_signed_contracts_of_ended_semesters` — signed line in spring 2025-2026 →
    one row; a signed line in the running fall 2026-2027 → no row; a `created` contract → no row.
  - `test_same_module_level_specialty_year_prints_once` — two groups L1/MI same module same
    year → `len(attestation.line_ids) == 1`; `row.level_label == "السنة 1 ليسانس (MI-name)"`
    (specialty name as stored); M1 group → `"السنة 1 ماستر (...)"`.
  - `test_line_without_group_uses_the_module_level` — module level L2, no group → `"السنة 2
    ليسانس (...)"`; a content line and an annex 02 line of that module and year → one row.
  - `test_year_label_is_isolated` — `row.year_label == "⁦2025-2026⁩"`.
  - `test_regenerate_after_semester_end_adds_it` — freeze 2026-11-15 generate, then freeze
    2027-02-10 `action_regenerate` → the fall row appears; hand rows kept.
  - `test_teacher_without_odoo_years_gets_an_empty_attestation` — no contract → wizard creates
    one with no row; `action_check` raises `UserError` ("no row").
  - `test_hand_row_plain_text` — FA creates a row `{text_module: "Analyse 1", text_level:
    "السنة 1 ليسانس", text_year: "2019-2020"}` → labels print the text; a hand row with neither
    `module_id` nor `text_module` raises `ValidationError`.
  - `test_check_needs_birth_date_and_arabic_name` — `action_check` raises without
    `birth_date`, then without `person.nom_arabe`; passes with both.
  - `test_birth_date_filled_from_employee` — employee `birthday` 1980-05-04 → generated
    attestation `birth_date == date(1980, 5, 4)`.
  - `test_one_live_attestation_per_teacher_and_company` — second wizard run raises
    `UserError`; after `handed` (or `cancelled`) a new one is created.
  - `test_no_to_complete_state` — `"to_complete" not in dict(STATES)`;
    `not hasattr(Attestation, "action_to_complete")`.
  - keep, adapted: `test_access_by_role`, `test_archived_teacher_still_generates`,
    `test_cancel_needs_a_reason`.
- [ ] **Step 2: Run** `t.sh "his_hr_academic" "/his_hr_academic:TestAttestation"` → FAIL.
- [ ] **Step 3: Implement.**
  - States: drop `to_complete`; `EDITABLE = ("generated",)`, `CANCELLABLE = ("generated",
    "checked", "signed")`; remove `action_to_complete`, `action_open_to_complete`,
    `_his_reason_methods` keeps `action_cancel` only.
  - `_his_sources(person, company)`: sheet lines of `SIGNED_CONTRACT_STATES` contracts of that
    company whose `contract_id.semester_id.date_end < today` (context_today). Missions gone.
  - Level and specialty of a row: the group's `level` / `specialty_id`, else the module's
    (`his.academic.module.level` / `specialty_id`; FLP lines often have no group).
  - `_his_snapshot`: one row per key `(module_id, level, specialty, semester.academic_year)`, first line wins (sorted by semester start, module code); row keeps
    `semester_id`, `module_id`, `group_id`; no hours. `birth_date` set from
    `employee.sudo().birthday` when empty.
  - Level label: `LEVEL_AR = {"L1": ("1", "ليسانس"), "L2": ("2", "ليسانس"), "L3": ("3",
    "ليسانس"), "M1": ("1", "ماستر"), "M2": ("2", "ماستر")}` → `"السنة %s %s (%s)"`, specialty
    part omitted when none; `text_*` wins when set.
  - `_one_live = UniqueIndex("(person_id, company_id) WHERE state NOT IN ('handed', 'cancelled')")`.
  - `action_check`: refuse no row / no `birth_date` / no `nom_arabe`, each with its own message.
  - Line constraint `_check_his_row`: `module_id or text_module`.
  - Files render inside `action_generate` / `action_regenerate` / `action_check` (cron and
    `files_pending` removed). File name `attestation_<teacher>_<attestation name>`.
  - `ATTESTATION_WRITABLE = {"line_ids", "manual_line_ids", "birth_date", "signed_scan"}`;
    `birth_date` writable only while `generated`.
  - Wizard: fields `company_id`, `person_id` (required); `academic_year` and the "all teachers"
    branch removed; message for a live one: "%(name)s already has an attestation in progress:
    finish or cancel it first."
  - Views: list/kanban/search without year, hours, missions, files_pending; form: `birth_date`
    editable in `generated`, one "Modules" page (module, level, year labels), "Added by Hand"
    with `module_id`, `group_id`, `semester_id` **or** `text_module`, `text_level`, `text_year`.
  - Mail: subject "Your HIS teaching attestation", body without the year.
  - Portal: the attestations table shows name, handed on, download (no year column).
  - `pre-migrate.py`: delete `his_acad_attestation_line` rows with `kind = 'mission'`;
    `UPDATE his_acad_attestation SET state = 'generated' WHERE state = 'to_complete'`; cancel
    every live attestation but the newest per `(person_id, company_id)` (log the count).
- [ ] **Step 4: Run** the three attestation test classes + `TestAttestationBatch`,
  `TestAttestationPortal` → PASS.
- [ ] **Step 5: Upgrade check** on a copy of a base with main's module and one `to_complete`
  attestation with a mission row (`base_update.sh`): `-u his_hr_academic` exits 0, no
  `odoo.schema`, row gone, state generated, cron record gone.
- [ ] **Step 6: Commit** `[REF] RH academique : attestation a la demande, sans missions ni heures`.

### Task 2: Letterhead script + real HR-07 template

**Files:**
- Create: `.superpowers/sdd/2026-12-11-hr-academic/odt/letterhead/lh_first.jpg`, `lh_next.jpg`
  (from the `.docx` media: `image2.jpeg` = first page with Republic/Ministry header,
  `image1.jpeg` = seal only; resized to 1240×1754, JPEG quality 85)
- Create: `.superpowers/sdd/2026-12-11-hr-academic/odt/add_letterhead.py`
- Modify: `.superpowers/sdd/2026-12-11-hr-academic/odt/make_attestation_odt.py`
- Modify: `his_hr_academic/report/acad_attestation.odt` (regenerated)
- Test: rewrite `tests/test_attestation_docs.py`

**Interfaces:**
- Produces: `python3 add_letterhead.py <in.odt> <out.odt>` — idempotent; adds
  `Pictures/lh_first.jpg`, `Pictures/lh_next.jpg` (manifest entries), page layouts
  `pm_first` (margins top 4.8 cm, bottom 2.8 cm, sides 1.8 cm) and `pm_next` (top 3.4 cm,
  bottom 2.8 cm) whose background is the stretched image covering the whole page, master pages
  `First_20_Page` (pm_first, `style:next-style-name="Standard"`) and `Standard` (pm_next), and
  sets `style:master-page-name="First_20_Page"` on the first paragraph's style. Background via
  `draw:fill="bitmap"` + `draw:fill-image-name` + `draw:fill-image` in `office:styles`
  (`style:repeat="stretch"`, `draw:background-size="full"`). **Verified 2026-12-14** on a
  generated HR-05 (LibreOffice of `his-odoo:py3o`): page 1 full header, page 2 seal, text clear
  of the footer. The script is already written (`odt/add_letterhead.py`, idempotent).
- Consumes: Task 1 fields.

- [ ] **Step 1: Failing tests** `tests/test_attestation_docs.py`:
  - `test_generated_odt_shows_the_fields` — the rendered `.odt` (`_odt` helper kept) contains
    the Arabic name, `04/05/1980`, the grade (Arabic), `"السنة 1 ليسانس"`, the isolated year,
    `"بطلب من المعني"`, the director name; contains no "Heures", no "Total", no French title.
  - `test_odt_carries_the_letterhead` — the template zip has `Pictures/lh_first.jpg` and a
    master page `First_20_Page`.
  - keep, adapted: `test_generate_attaches_pdf_and_docx`, `test_regenerate_replaces_its_own_files_only`,
    `test_checked_files_show_the_rows_added_by_hand` (a text row), `test_attestation_print_needs_the_groups`,
    `test_faculty_affairs_downloads_the_attestation_template`; drop the bulk/cron test.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the generator: Arabic only, RTL, layout of `شهادة تدريس.docx`:
  title "شهادة تدريس"; "يشهد المدير البيداغوجي، لدى المعهد العالي للعلوم، أن:"; teacher
  `{teacher_name_ar}`, "المولود(ة) بتاريخ: {birth_date_label}", "الرتبة العلمية:
  {grade_label_ar}"; "قد درس(ت) بالمعهد العالي للعلوم المقاييس التالية:"; table
  `المقاييس المدرسة | طور التكوين | الموسم الدراسي` looping `objects.line_ids` with
  `line.module_label`, `line.level_label`, `line.year_label`; "التاريخ: {date_label}" and
  "المدير البيداغوجي" + `{signatory_ar}`; last line "سلمت هذه الشهادة بطلب من المعني، لاستعمالها
  في حدود ما يسمح به القانون". The institution name in the body comes from
  `company_name_ar` (keep that one label). Then `add_letterhead.py`; copy to the module.
- [ ] **Step 4: Run** → PASS. Render with `render_hr07.py` (new, like `render_hr03.py`,
  fictional teacher, rolled back) on a py3o UI base; **look at the PDF as images**: letterhead
  on page 1, rows right-to-left, year order kept, nothing under the footer.
- [ ] **Step 5: Commit** `[IMP] RH academique : vraie attestation HR-07 sur papier a en-tete`.

### Task 3: Real HR-04 + rules pages + letterhead on HR-03/05/06

**Files:**
- Modify: `.superpowers/.../odt/make_contract_odt.py` (hr04 block), `make_sheet_odt.py` (none
  but the letterhead pass)
- Modify: `his_hr_academic/models/his_acad_contract.py` (new labels)
- Modify: `his_hr_academic/report/acad_contract_hr04.odt`, `hr05.odt`, `hr06.odt`, `acad_sheet.odt`
- Test: `tests/test_contract_docs.py`

**Interfaces:**
- Produces on `his.acad.contract` (computed, non stored, `_compute_doc_labels`):
  `modules_label` (module names of the lines, "، "-joined, unique, sheet order),
  `weekly_total_label`, `weekly_lecture_label`, `weekly_td_label`, `weekly_tp_label` (sums of
  `hours_lecture` / `hours_td` / `hours_tp` of the lines, `%g`), `semester_hours_label` (sum of
  `planned_hours`, `%g`).

- [ ] **Step 1: Failing tests** in `test_contract_docs.py`:
  - `test_hr04_labels` — two lines (3+1.5+0, 1.5+0+1.5 weekly, 14 weeks) → total `"7.5"`,
    lecture `"4.5"`, td `"1.5"`, tp `"1.5"`, semester `"105"`, modules joined.
  - `test_hr04_odt_has_the_real_articles` — rendered HR-04 contains "المادة 9", "مستشير",
    "03 أسابيع بعد نهاية فترة الامتحانات", "الأحكام التنظيمية الخاصة", "القانون الداخلي
    للأستاذ", "بصمة الأصبع", and the module names.
  - `test_outgoing_templates_carry_the_letterhead` — hr04/05/06 and the sheet templates have
    `Pictures/lh_first.jpg`; `acad_pay_table.odt` does not.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the hr04 block as the PDF `عقد_التدريس.pdf` (articles 1-9, text
  retyped clean: the PDF extracts with doubled alef / split lam-alef), fields: parties block
  (existing labels), `season_label`, `academic_year`, `modules_label`, the five hour labels,
  `total_amount_label`; then two page-break sections: "الأحكام التنظيمية الخاصة بـ «الطاقم
  التدريسي» بالمعهد العالي للعلوم" (5 sections as the PDF) and "القانون الداخلي للأستاذ"
  (preamble + articles 1-15), each ending with `{teacher_name}`, "قرأ ووافق عليه", signature
  and fingerprint boxes. Run `add_letterhead.py` on hr04, hr05, hr06 and the HR-03 sheet.
- [ ] **Step 4: Run** → PASS; render HR-04 (fictional teacher) and HR-03 and look at them.
- [ ] **Step 5: Commit** `[IMP] RH academique : vrai contrat HR-04, pages de regles, en-tete HIS`.

### Task 4: The real pieces list

**Files:**
- Modify: `his_hr_academic/models/his_hr_document.py` (type extension), `models/his_acad_contract.py`
- Modify: `his_hr_academic/data/his_acad_document_types.xml` (new records only; renames by migration)
- Create: `his_hr_academic/migrations/19.0.1.2.0/post-migrate.py`
- Test: `tests/test_contract_file.py`

**Interfaces:**
- Produces: `his.hr.document.type.his_acad_yearly = fields.Boolean(string="Renewed Each Academic Year")`;
  `his.acad.contract._his_year_start() -> date` = 1 June of the first year of
  `semester_id.academic_year` ("2026-2027" → `date(2026, 6, 1)`).

- [ ] **Step 1: Failing tests:**
  - `test_real_pieces_list` — asked types (`his_academic`, active) = photo, ID card, crossed
    cheque, social security card, home-university authorisation, latest rank decision, last
    diploma; the CV type is archived.
  - `test_yearly_piece_before_june_does_not_count` — authorisation accepted (`checked_on`)
    2026-05-31 → missing for a 2026-2027 contract; 2026-06-01 → present.
  - `test_send_opens_a_new_request_for_a_yearly_piece` — returning teacher with last year's
    accepted authorisation: `action_send` creates a new pending authorisation document.
  - `test_reminder_cron_rechecks_completeness` — all pieces accepted after send, cron run →
    contract `complete`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement:** new records `doc_type_acad_social_security`,
  `doc_type_acad_rank_decision` (yearly, multiple); `_his_missing_pieces` treats a yearly type as
  present only with an accepted document whose `checked_on >= _his_year_start()`; `action_send`
  creates a request for every missing yearly type even if older documents exist; the reminder
  cron calls `_his_check_complete()` first. `post-migrate.py`: rename (en + fr + ar `name`
  jsonb) bank → "Teacher: crossed cheque", diplomas → "Teacher: last diploma", employer
  authorisation → "Teacher: home-university authorisation" (+ yearly, multiple), archive CV.
- [ ] **Step 4: Run** → PASS (+ `TestContractFile` whole class).
- [ ] **Step 5: Commit** `[IMP] RH academique : liste reelle des pieces, pieces annuelles`.

### Task 5: Pay pro rata by default

**Files:** `models/res_company.py`, `migrations/19.0.1.2.0/post-migrate.py`, `tests/test_pay_settings.py`

- [ ] **Step 1: Failing test** `test_default_is_pro_rata` (new company → `"pro_rata"`).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3:** default `"pro_rata"`; post-migrate `UPDATE res_company SET
  his_acad_short_progress = 'pro_rata'`; help text cites the contract ("pro rata deduction").
- [ ] **Step 4: Run** `TestPaySettings`, `TestPayRun` → PASS (fix tests that relied on hold by
  setting `hold` explicitly).
- [ ] **Step 5: Commit** `[IMP] RH academique : paie au prorata par defaut (contrat)`.

### Task 6: Translations, HANDOFF, full check, review

- [ ] `i18n.sh` + `po.sh` (fr/ar json `_91`), diff po vs main for dropped msgids and new `#:`
  refs; `TestLangue*` pass.
- [ ] HANDOFF: PR 10 section (on request, missions out, past years by hand, letterhead limit
  for IRA/HTC, HR-04 needs native proofreading, pieces yearly from 1 June, pro rata, open
  absence-cost question); fix "PR 8 open" line.
- [ ] Full CI replay (own db), 0 failure, 0 `odoo.schema`; lint (ruff, pylint-odoo).
- [ ] Screens: attestation form (fr.fa / ar user) rendered and looked at.
- [ ] Independent reviewer on the whole branch; fix Critical/Important test-first.
- [ ] Ask the user before push / PR / merge / staging.
