# HR redesign step 1 ("My Space" + "To Do") Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One app tile where an employee sees their balance, tasks and requests, and where every HR task assigned to a user is listed and opens in one click.

**Architecture:** New glue module `his_hr_space` (depends `his_hr_qvp`, `his_hr_pay`). "To Do" = a window action on the user's own `mail.activity` records on HR models, labelled by a `res_model -> label` map. "My Space" = a `TransientModel` record computed for the logged-in user, opened by a server action.

**Tech Stack:** Odoo 19 Community, Python, XML views, SCSS (his_theme `--his-*` tokens), `i18n/fr.po` + `i18n/ar.po`.

**Spec:** `docs/superpowers/specs/2026-12-06-hr-redesign-step1-my-space-design.md`

## Global Constraints

- English source strings; `i18n/fr.po` and `i18n/ar.po` with 0 untranslated terms (code terms need the `#. odoo-python` marker, see `.superpowers/refs.py` in older worktrees).
- No change to his_theme, to the ten `his_hr_*` modules, or to who receives which task.
- Only `--his-*` tokens in SCSS; no gradient, shadow, emoji, rounded card.
- Commits: author Endeavor, French `[ADD]/[FIX]/[DOC]` subject, no Co-Authored-By, no "Generated with".
- Comments in French, unaccented ASCII in Python.
- Module added to `MODULES` in `.github/workflows/ci.yml`.

## Review Focus

- A user with no employee record (admin, OdooBot-run cron) opens My Space: expects the "not linked" line, no crash. Test in Task 2.
- An activity on a record the user cannot read: expects core's fallback form, not an AccessError. Test in Task 1.
- Another user's `his.hr.space` id typed in the URL: expects an access error. Test in Task 2.
- A closed QVP campaign or an already answered questionnaire: no "Answer" row. Test in Task 2.
- A manager who is also an employee: own anomaly and team tasks both in To Do, nobody else's. Test in Task 1.

---

### Task 1: Module, "To Do" list and app tile

**Files:**
- Create: `his_hr_space/__init__.py`, `__manifest__.py` (version `19.0.1.0.0`, depends `his_hr_qvp`, `his_hr_pay`), `models/__init__.py`, `models/mail_activity.py`, `views/mail_activity_views.xml`, `views/menus.xml`, `static/description/icon.svg`, `README.md`, `tests/__init__.py`, `tests/common.py`, `tests/test_todo.py`
- Modify: `.github/workflows/ci.yml` (append `his_hr_space` to `MODULES`)

**Interfaces:**
- Produces: `HR_KINDS` (dict `res_model -> label`, module `odoo.addons.his_hr_space.models.mail_activity`); `mail.activity.his_hr_kind` (Char, computed); `mail.activity.his_is_hr` (Boolean, computed, `search=`); `mail.activity.action_his_open() -> dict`; xmlids `his_hr_space.menu_his_space_root`, `his_hr_space.action_his_todo`, `his_hr_space.mail_activity_view_kanban_his_todo`; test base `HisSpaceCase(HisQvpCase)` in `tests/common.py`.

- [ ] **Step 1: Write the failing tests** in `tests/test_todo.py` (base `HisSpaceCase`, which only adds `cls.Activity = cls.env["mail.activity"]`):
  - `test_todo_lists_own_hr_tasks_only`: an anomaly-style activity on `self.employee` record of `his.hr.mobility.request` for `manager_user`, a todo on a `res.partner` for `manager_user`, a todo on the same request for `talent_user`. `Activity.with_user(manager_user).search(action domain)` returns only the first. Action domain read from `env.ref("his_hr_space.action_his_todo").domain` evaluated with `uid`.
  - `test_kind_label`: activity on `hr.leave` -> `his_hr_kind == "Time off"`; on `his.hr.qvp.campaign` -> `"Rate my team"`; on `his.hr.mobility.request` -> `"Mobility"`.
  - `test_open_leave_as_manager`: Sara's leave submitted (annual type, `employee_id=self.employee`), manager's approval activity (`hr_holidays.mail_act_leave_approval`) `.with_user(manager_user).action_his_open()` -> `res_model == "hr.leave"`, `res_id == leave.id`.
  - `test_open_training_registration_light_form`: `self._register(self._ready(), self.employee)`, activity for manager on it; result `views[0][0] == registration.with_user(manager_user).get_formview_id()`.
  - `test_open_rate_my_team`: `self._campaign(self._staff(1, self.dept_a))`; the manager's campaign activity `.action_his_open()` -> `id == env.ref("his_hr_qvp.action_his_qvp_rating").id` (compare the returned `id`), never `res_model == "his.hr.qvp.campaign"`.
  - `test_open_unreadable_record_falls_back`: activity for `employee_user` on a `his.hr.pay.sheet` (unreadable for an employee) -> returned `res_model == "mail.activity"`.

- [ ] **Step 2: Run** `./t.sh his_hr_space /his_hr_space` (worktree harness, see Task 4 setup). Expected: FAIL (module/fields missing).

- [ ] **Step 3: Implement** `models/mail_activity.py`:
  - `HR_KINDS` labels (wrapped in `_lt`): `hr.leave` Time off, `hr.leave.allocation` Allocation, `his.hr.time.anomaly` Attendance, `his.hr.overtime.request` Overtime, `his.hr.time.alert` Attendance alert, `event.registration` Training, `event.event` Training session, `his.hr.mobility.request` Mobility, `his.hr.qvp.campaign` Rate my team, `his.hr.retention.case` Retention, `his.hr.turnover.report` Turnover, `his.hr.development.action` Development plan, `his.hr.training.need` Training need, `his.hr.training.plan` Training plan, `his.hr.document` HR document, `his.hr.deadline` Deadline, `his.hr.departure` Departure, `his.hr.contract.review` Contract review, `his.hr.cnas.reduction` CNAS reduction, `his.hr.hiring` Hiring, `hr.applicant` Recruitment, `hr.job` Position, `his.hr.job.request` Job request, `hr.employee` Employee file, `his.hr.pay.sheet` Payroll.
  - `_search_his_is_hr(operator, value)` -> `[("res_model", "in", list(HR_KINDS))]` (negated for `!=`/False).
  - `action_his_open()`: `ensure_one`; campaign -> `self.env["ir.actions.act_window"]._for_xml_id("his_hr_qvp.action_his_qvp_rating")`; record not readable (`has_access("read")` False) -> `super().action_open_document()`; else `record.get_formview_action()`.
- `views/mail_activity_views.xml`: kanban `mail_activity_view_kanban_his_todo` (`create="0"`, `action="action_his_open" type="object"`, class `o_his_space_todo`), card = `his_hr_kind` + `date_deadline` (`widget="remaining_days"`) on line 1, `summary` else `res_name` on line 2; action `action_his_todo` (name "To Do", `view_mode` kanban, `view_ids` pinned to that kanban, domain `[('user_id', '=', uid), ('his_is_hr', '=', True)]`, `context` `{'create': False}`, help = spec's empty-state text).
- `views/menus.xml`: root `menu_his_space_root` "My Space", `sequence="1"`, `web_icon="his_hr_space,static/description/icon.svg"`, groups `his_hr_leave.group_hr_employee`; child `menu_his_todo` "To Do" sequence 20. (Task 2 adds "My Space" child at 10 and sets the root action.)
- Icon: 100x100 SVG, `#003874` square, white outline of a check mark in a list (provisional, noted in README).

- [ ] **Step 4: Run** the module tests. Expected: PASS.

- [ ] **Step 5: Commit** `[ADD] his_hr_space : liste « A traiter » (taches RH de chacun, ouvertes en un clic)`.

---

### Task 2: "My Space" page

**Files:**
- Create: `models/his_hr_space.py`, `views/his_hr_space_views.xml`, `security/ir.model.access.csv`, `security/his_hr_space_security.xml`, `tests/test_space.py`
- Modify: `__manifest__.py` (data), `models/__init__.py`, `views/menus.xml`

**Interfaces:**
- Consumes: `action_his_todo`, `mail_activity_view_kanban_his_todo`, `his_is_hr` (Task 1).
- Produces: model `his.hr.space` with fields `employee_name`, `employee_line` (Char), `has_employee` (Boolean), `annual_available` (Float), `pending_count` (Integer), `activity_ids` (M2m `mail.activity`), `activity_count` (Integer), `qvp_label` (Char, empty when nothing to answer), `leave_ids` (M2m `hr.leave`), `need_ids` (M2m `his.hr.training.need`), `mobility_ids` (M2m `his.hr.mobility.request`); methods `action_his_open()` (model method, returns form action), `action_his_new_leave()`, `action_his_new_need()`, `action_his_new_mobility()`, `action_his_answer_qvp()` (returns `ir.actions.act_url`, `target: self`); server action `his_hr_space.action_server_his_space`.

- [ ] **Step 1: Write the failing tests** in `tests/test_space.py`:
  - `test_balance_and_pending`: allocate 10 annual days to `self.employee` (validated), submit one 1-day annual leave as `employee_user`; `space = Space.with_user(employee_user).create({})` -> `annual_available == 9`, `pending_count == 1`, `leave_ids == leave`.
  - `test_only_own_requests`: a leave of `manager_emp` exists; not in Sara's `leave_ids`; Sara's `self._request()` mobility in `mobility_ids`; a need created by Sara in `need_ids`.
  - `test_tasks_are_todo_list`: `activity_ids` equals the Task 1 domain search as the same user.
  - `test_qvp_row`: `_campaign` on a staff employee -> that user's space `qvp_label` non-empty and `action_his_answer_qvp()["url"]` ends with the user_input `get_start_url()`; after `campaign` closed (`_his_close` or state write in sudo) -> `qvp_label` empty; after `_reply` + done -> empty.
  - `test_no_employee`: user with group_hr_employee and no employee -> `has_employee` False, no exception.
  - `test_other_users_space_denied`: Sara's space `.with_user(manager_user).read(["employee_name"])` raises `AccessError`.
  - `test_open_action`: `env.ref("his_hr_space.action_server_his_space").with_user(employee_user).run()` returns `res_model == "his.hr.space"` with a `res_id` created by Sara.

- [ ] **Step 2: Run** module tests. Expected: FAIL.

- [ ] **Step 3: Implement**
  - `his.hr.space(models.TransientModel)`, `_description = "My Space"`, `_transient_max_hours = 24`. All fields computed non-stored from `self.env.user.employee_id` (identity line from `hr.employee.public` in the user's env: `job_title or job_id.name`, `department_id.name`, `parent_id.name`, joined by " · ", empty parts dropped).
  - Balance: `env.ref("his_hr_leave.leave_type_annual").with_context(employee_id=emp.id).virtual_remaining_leaves`.
  - Pending: own `hr.leave`, `state in ("confirm", "validate1")`. `leave_ids`: own, `state in ("confirm", "validate1")` or (`validate` and `date_to >= now`), order `date_from`.
  - Needs: own (`employee_id = emp`), state not in the need's closed states (read `STATES` in `his_hr_training/models/his_hr_training_need.py`). Mobility: own, state not in its final states (read `STATES` there).
  - QVP: `his.hr.qvp.answer` sudo, `employee_id = emp`, `state = "invited"`, `campaign_id.state = "open"`, limit 1; label `"%s %s" % (_("Quality of work life questionnaire"), month formatted with babel in the user lang, e.g. "décembre 2026")`. `action_his_answer_qvp` re-runs that search (sudo) and returns `{"type": "ir.actions.act_url", "url": user_input.get_start_url(), "target": "self"}`; `UserError` if none (closed meanwhile).
  - `action_his_new_leave`: `hr.leave` form, `target current`, context `default_holiday_status_id` annual, `default_employee_id` emp. New need / mobility: their existing actions (`his_hr_training.action_his_hr_training_need`, `his_hr_mobility.action_his_hr_mobility_request`) as form with `default_employee_id`.
  - Security: access for `his_hr_leave.group_hr_employee` 1,1,1,0; global `ir.rule` `[('create_uid', '=', user.id)]`.
  - Form `his_hr_space_view_form` (`create="0" edit="0"`, class `o_his_space`), the 5 sections of the spec in order; activities = `activity_ids` with an inline kanban same markup as Task 1 (`action="action_his_open" type="object"`); request lists = inline kanbans with `action="get_formview_action" type="object"`; each section `invisible` when empty; shortcuts as `btn-secondary` buttons (`type="action"` to `action_his_my_documents`, `hr_holidays.hr_leave_action_my`).
  - Server action `action_server_his_space` (`model_his_hr_space`, code `action = model.action_his_open()`); menu `menu_his_space` "My Space" sequence 10; root `action` = the server action.

- [ ] **Step 4: Run** module tests. Expected: PASS.

- [ ] **Step 5: Commit** `[ADD] his_hr_space : page « Mon espace » (solde, taches, demandes en cours, raccourcis)`.

---

### Task 3: Registre style, translations, rendering

**Files:**
- Create: `static/src/his_space.scss` (bundle `web.assets_backend`), `i18n/his_hr_space.pot`, `i18n/fr.po`, `i18n/ar.po`
- Modify: `__manifest__.py` (assets), `README.md`

- [ ] **Step 1:** SCSS scoped to `.o_his_space, .o_his_space_todo`: section titles in `var(--his-font-label)` + `letter-spacing: var(--his-label-tracking)`; kanban cards flattened to rows (`border: 0; border-bottom: 1px solid var(--his-line); border-radius: var(--his-radius); box-shadow: none`), overdue date `var(--his-red)`; balance figure large in `var(--his-navy)`; below 576px buttons `w-100`. RTL: no hard `left/right` (use logical properties).
- [ ] **Step 2:** export pot, write fr.po and ar.po (fr: "Mon espace", "À traiter", "Congé", "Avis de mobilité"... ar: "مساحتي", "مهامي"), add missing `#:` refs/`odoo-python` markers, run the i18n check: 0 missing.
- [ ] **Step 3:** render as employee (walid) and manager (karim) on the local UI server (`ui.sh up -u his_hr_space` after `-i`), desktop 1440x900 and phone 390x844, French then Arabic; look at each screenshot; fix what's wrong.
- [ ] **Step 4: Commit** `[ADD] his_hr_space : style Registre, traductions francaise et arabe`.

---

### Task 4: Ship

- [ ] Worktree harness: copy `t.sh`, `i18n.sh`, `ci_replay.sh`, `ui.sh`, `.superpowers/refs.py` from `.worktrees/hr-bugs-lot4`, add `his_hr_space` to the CI module list in `ci_replay.sh`.
- [ ] Ruff format/check + pylint-odoo as CI does; full local CI replay: 0 failed.
- [ ] One fresh reviewer (most capable model) on the whole branch; fix findings RED->GREEN.
- [ ] Push, PR to main (English body), merge on green.
- [ ] Staging: `odoo-upgrade his_hr_space --install`; smoke as Walid and Karim (render, fr), log in the memory note.
