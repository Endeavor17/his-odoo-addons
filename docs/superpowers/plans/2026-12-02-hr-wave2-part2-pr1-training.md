# HR Wave 2 part 2, PR 1: continuous training (`his_hr_training`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new module, `his_hr_training`. It runs W2-07 as one process for approved schools and HTC:
- needs consolidated from managers, employees, job requests, development actions and skill gaps;
- a yearly plan with a budget cap, approved once by the HR manager and the director;
- sessions on Event, with exceptions for anything outside the plan or the budget, provider documents filed once, and a purchase order through the Finance procedure;
- shared rooms, manager confirmation of participants, calendar invitations as acknowledgement, attendance;
- a hot evaluation by survey, a generated report, certificates filed in the employee file, and a closed training file.

It also carries the development plan (actions per employee) that PR 2 and PR 3 reuse.

**Architecture:**
- **Sessions:** a training session is an `event.event` of the new type "Training", beside Wave 1's "Induction". A HIS status field (`his_training_state`) drives the flow; Event's own stages are left alone.
- **Plan and needs:** HIS models (`his.hr.training.plan`, `.plan.line`, `.need`). Development actions are `his.hr.development.action`.
- **Purchase:** the purchase order is a normal RFQ, sent to Finance through Finance's own choice wizard, run as the HR Training user. Every Finance check therefore applies unchanged.
- **Automation:** one daily cron runs every deadline (exception, order, confirmation, acknowledgement, J-1, J+1 evaluation, report).

**Tech Stack:** Odoo 19 Community, `event`, `calendar`, `survey`, `hr_skills` / `hr_skills_event`, `purchase` with `his_purchase` / `his_purchase_finance`.

**Spec:** `docs/superpowers/specs/2026-12-02-hr-wave2-part2-talent-design.md`:
- §6.3 (all), §6.2 (roles), §6.6 (training settings), §3 (anti-goals "Bypassing Finance", "A wait without a deadline", POS);
- §4 rows W2-07 Δ1-Δ11 and "Development plan".

Interfaces it relies on (all on main):
- `his_hr_dossier`: `res.company._his_hr_user(role)` with roles `training`, `head`, `director`; `res.users._his_lang_env()`; `his.hr.document` (`employee_id`, `type_id`, `file`, `file_name`) and `his.hr.document.type` (`stage`, `confidentiality`, `multiple`); groups `group_hr_training`, `group_hr_head`, `group_hr_director`, `group_hr_team_manager`, `group_hr_talent`.
- `his_hr_leave`: `group_hr_employee`; `his.hr.document.type.employee_visible`.
- `his_hr_lifecycle`:
  - `event.event.his_is_induction`, `his_calendar_event_id`, `_his_participants()`;
  - `event.registration.his_employee_id`, `_his_on_attended()`;
  - xmlid `his_hr_lifecycle.event_type_induction`.
- `his_hr_recruitment`: `his.hr.job.request.action_decide()`, its `decision` (`training`) and `state` (`other`).
- `his_purchase`: `purchase.order.his_choice_*`; wizard `his.purchase.choice` (`order_id`, `criterion`, `note`).
- `his_purchase_finance`: `action_confirm()` with context `his_send_to_finance`, `_his_mark_sent()`, `_his_may_certify_service(user)`, `_his_awaits_service()`, `_his_certify_service(period, note)`, group `his_purchase_finance.group_finance`, `his.supplier.document` (`partner_id`, `doc_type`, `expires_on`, `status`).
- `hr_skills`: `hr.employee.current_employee_skill_ids`, `hr.job.job_skill_ids` (`skill_id`, `level_progress`), `hr.resume.line.event_id`.

## Rulings (decided without asking; reviewed at the end)

1. **Dependencies:** `his_hr_lifecycle`, `his_hr_recruitment`, `his_hr_leave`, `his_purchase_finance`. `his_hr_recruitment` is added to the spec's list, for the "job request decided training" hook.
2. **Settings:** `ir.config_parameter` keys under `his_hr.`, shown in a "Training" block of the HR Files settings page, each labelled "(to validate)":
   - `training_exception_hours` 72, `training_confirm_hours` 48, `training_order_hours` 48, `training_ack_hours` 48;
   - `training_evaluation_days` 1, `training_report_days` 2, `training_cost_tolerance` 0 (percent);
   - required documents per provider kind, comma-separated: `training_docs_school` = `proforma,technical_sheet,trainer_cv,approval`, `training_docs_htc` = `proforma,technical_sheet,trainer_cv`, `training_docs_inhouse` = `technical_sheet`.
   - Deadlines are calendar hours from the triggering moment.
3. **Provider kinds:** `school` (state-approved), `htc` (internal), `inhouse` (an HIS colleague; no cost, no order).
   - A partner's `his_training_provider` is `school` or `htc`. `inhouse` exists only on sessions and plan lines.
   - A school's approval is valid when it has an `his.supplier.document` of the new type `training_approval` whose `status` is neither `expired` nor `non_compliant` on the session start date.
   - **The approval is enforced at the documents gate** (the session cannot leave `documents`), not when the provider is picked.
4. **Training status:**
   - `draft` → `documents` (button "Collect documents").
   - `documents` → `ready` or `exception` (button "Check", only when complete).
   - `exception` → `ready` (both approvals) or `refused` (reason).
   - `ready` → `confirmed`, automatically when the order is in `purchase`/`done` (or there is no cost), every registration is confirmed, and a room is set.
   - `confirmed` → `done` (button "Mark done") → `closed` (button "Close").
   - `cancelled` from any status before `done`.
   - The status is changed only by these methods: `write` refuses a manual `his_training_state` without context `his_training_state`.
5. **Exception reasons**, any of:
   - no plan line, the plan is not `approved`, or the line is `outside_plan`;
   - `his_cost` > line estimate × (1 + tolerance);
   - `his_cost` + plan committed > plan budget.
   - Cost-based reasons never apply when `his_cost` is 0.
   - **Approvals:** the HR manager (group head) and the director (group director) each click "Approve exception"; both are needed. Due at `his_exception_due` = check time + 72 h.
   - **Reminder** at the deadline to whoever has not approved. **Escalation** 24 h later: an activity to the director holder.
6. **Committed amount of a plan:** the sum of `amount_untaxed`, in company currency, of training POs in state `purchase`/`done` for training sessions of the same company whose `date_begin` falls in the plan year. Sessions outside the plan count too, since the budget is yearly.
7. **Purchase order:** wizard `his.hr.training.order` (`event_id`, `criterion` default `quality`, `note`).
   - **Creating it:** sudo, `partner_id` = provider, one line with the product `product_training_service` (service, purchase_ok, `name` = session name, qty 1, `price_unit` = `his_cost`), `his_training_event_id` set. The session's proforma file is copied as an `ir.attachment` on the PO.
   - **Sending it:** then `his.purchase.choice` is created with the same criterion and note, sudo, and `action_confirm()` runs with context `his_send_to_finance=True`. Finance's checks (identifiers, quote file, note for "usual"/"other" criteria and for the 3-quote exception) raise as usual. The user stays the HR Training user, so `his_chosen_by_id` is them.
   - **Deadline:** `his_order_due` = now + 48 h, with an activity "Confirm training order" on the PO to the Finance user (first active member of `group_finance` by id, else admin).
   - **Late:** at the deadline, a reminder to the same Finance user; 24 h later, an activity to the HR head holder "Training order late".
8. **Service attestation:** `purchase.order._his_may_certify_service(user)` returns True for a PO with `his_training_event_id` when the user is in `group_hr_training` or `group_hr_head`. "Close" calls `_his_certify_service(period, note)` when `_his_awaits_service()`.
9. **Rooms:** `his.hr.training.room` has no `company_id`. `event.event.his_room_id` sits on every event, induction included. Constraint: no two events whose `his_training_state`/stage is not cancelled overlap (`date_begin < other.date_end and date_end > other.date_begin`) in the same room. A head count above capacity is a warning (onchange), not an error.
10. **Participants:**
    - **Registering:** registrations are created from needs (`action_his_register_needs`) or by hand with an employee. `partner_id` is the employee's user partner, else `work_contact_id`.
    - **Asking managers:** on entering `ready`, or on any registration added later before `done`, each registration gets `his_confirm_state = pending` and `his_confirm_due` = now + 48 h. One activity per manager per session goes on the event ("Confirm or replace your team's participants"). An employee without a manager goes to the training holder.
    - **Manager rights:** team managers get read on `event.event` (training events only) and on `event.registration` (their direct reports, by record rule). Confirm and replace are methods that check `his_employee_id.parent_id.user_id == env.user` (or HR Training) and then write sudo.
    - **Late answers:** a reminder at the deadline; 24 h later, the training holder gets an activity listing the unconfirmed participants.
    - **Replacing:** cancels the old registration (its needs go back to `open`) and creates a confirmed one for the new employee, who must be a direct report of the same manager (HR Training: anyone).
11. **Invitations:**
    - **Sending:** on `confirmed`, one `calendar.event` (stored in Wave 1's `his_calendar_event_id`; organiser = training holder; attendees = participants' partners). `his_invited_on` = now. Registrations added later are appended as attendees.
    - **Acknowledgement:** `his_ack` is computed from the attendee's `state`.
    - **Reminders:** a participant still `needsAction` 48 h after the invitation gets one reminder (`his_ack_reminded`). J-1 (date_begin − 1 day): every confirmed participant gets a reminder (`his_j1_sent` on the event).
    - **Declining:** a `calendar.attendee` write to `declined` on a training meeting posts on the registration and gives the manager (else the training holder) an activity "X declined: replace or confirm presence". The registration stays.
    - **Messages:** to participants, `message_notify` on the registration to their partner (inbox, plus email when they have one).
12. **Attendance and history:**
    - **History:** Wave 1's `EventRegistration.write` filter becomes `r.event_id._his_records_history()`. That method is `his_is_induction` in `his_hr_lifecycle`; this module extends it with `or his_is_training`. Training attendance thus writes the resume line through the existing `_his_on_attended`, which this module extends to mark the registration's needs `done`.
    - **No-shows:** on "Mark done", registrations neither `done` nor `cancel` get `his_no_show`. If no validated `hr.leave` of the employee overlaps the session, their manager gets a message.
13. **Hot evaluation:**
    - **Questionnaire:** `survey_training_evaluation` (data, `access_mode` token, `scoring_type` `scoring_without_answers`). Five simple-choice 1-5 questions (content relevance, trainer, organisation, usefulness for the job, overall), each answer with `answer_score` 1-5, plus one text question. `event.event.his_evaluation_survey_id` defaults to it.
    - **Sending:** on day `date_end.date() + training_evaluation_days`, each attended registration gets `survey._create_answer(user=employee user or email=work email, check_attempts=False)`, stored in `his_evaluation_input_id`, and is notified with the link.
    - **Who reads it:** `group_hr_training` implies `survey.group_survey_user`, and the data survey's `user_id` is the training holder at send time. Managers have no survey rights.
14. **Report:**
    - **When:** at `date_end.date() + training_report_days`, or as soon as every sent answer is `done`.
    - **What:** a QWeb PDF `his_hr_training.report_training_evaluation`, with attendance rate (attended / confirmed), response rate, average of `answer_score` per question, the average `scoring_percentage`, and the text answers. It is attached to the event (`his_report_attachment_id`).
    - **Who gets it:** an activity "Review training report" to the HR head holder, and a `message_notify` to the director holder's partner.
15. **Certificates:**
    - **Filing:** `event.registration.his_certificate_file` / `_name`; writing a file creates (or replaces the file of) an `his.hr.document` of type `doc_type_training_certificate`. Data noupdate: `stage` contract, `confidentiality` hr, `multiple`, `employee_visible`. Document name "<session> certificate".
    - **Links:** the document goes in `his_certificate_doc_id` and on the resume line, as the new `hr.resume.line.his_certificate_doc_id` (groups `hr.group_hr_user`).
    - `his_no_certificate` (Boolean) is the explicit "none" (spec §6.3).
16. **Close:**
    - **Requires:** `done`, `his_report_attachment_id` set, every attended registration with a certificate document or `his_no_certificate`, and the service attested when there is an order. "Close" attests it itself when the user may (ruling 8).
    - **Cost:** sets `his_cost_share` = order `amount_untaxed` / number attended (0 without order).
17. **Needs:**
    - **Fields:** `name` (required), `theme_id` and `skill_id` optional.
    - **Sources:** `manager`, `employee`, `job_request`, `development`, `skill_gap`, `hr`.
    - **States:** `proposed` → `open` → `planned` → `done`, or `cancelled`.
    - **Who creates them:** an Employee-only user may create only for their own employee, always `proposed`. Their manager gets an activity and `action_validate()` makes it `open`. Managers and HR create `open`.
    - **Planned:** a need is `planned` once it has `plan_line_id`, and goes back to `open` when unlinked.
    - **Job requests:** after `action_decide`, a request with decision `training` and state `other` gets one need (source `job_request`, department, headcount, name = job title) if it has none.
    - **Skill gaps:** `action_refresh_skill_gaps()` (training/HR) creates one need per (employee, skill) where the employee's current level_progress is below the job's required one, or the skill is missing. It skips pairs that already have a need in proposed/open/planned.
18. **Development actions:**
    - **Fields:** `employee_id`, `kind` (`training`/`mentoring`/`coaching`/`mobility`/`other`), `name`, `owner_id` (default uid), `due_date`, `state` (`open`/`done`/`cancelled`), `origin` (`manual`/`followup`/`mobility`/`retention`/`quarterly`), `theme_id` (required when kind is training), `need_id`.
    - **Needs:** creating one of kind `training` creates its need (source `development`).
    - **Reminders:** the cron gives the owner an activity on the due date while it is open.
    - **Who reads them:** the employee (own), the owner, Talent, training, head.
19. **Plan:**
    - **Fields:** unique (company, year), `budget` required > 0 to submit, `state` (`draft`/`submitted`/`approved`/`refused`).
    - **Submitting:** checks Σ estimated ≤ budget and sets `decision_due` = today + 3 days. "Approve" records the head or the director (`head_approved_by_id`, `director_approved_by_id`); both make it `approved`. Refuse needs a reason and is `refused`; `action_reset` takes it back to `draft`.
    - **Reminders:** at `decision_due`, a reminder to the missing approvers; the next day, an escalation to the director holder.
    - **Later lines:** a line created while the plan is `approved` is `outside_plan`.
    - **Quarterly review:** on 1 Jan, 1 Apr, 1 Jul and 1 Oct, the cron gives the training holder a "Review the training plan" activity on that year's approved plan.
20. **Access:**
    - **HR Training:** full rights on every new model, plus event rights through `event.group_event_user` (already implied).
    - **HR head:** the same, plus approvals. **Director:** reads plans, lines and training events, and approves.
    - **Team manager:** reads training events and their team's registrations, and creates needs for their team.
    - **Employee:** reads their own registrations, needs and development actions, and creates their own proposed need.
    - Talent reads and writes development actions.
    - No ACL on `base.group_user` for `his_` models.
21. **Cron:** one daily `his.hr.training.plan._cron_his_training(now=None)` runs, in order:
    - plan deadlines;
    - quarterly review;
    - session exception deadlines;
    - order deadlines;
    - confirmation deadlines;
    - `_his_try_confirm` on `ready` sessions;
    - acknowledgement reminders;
    - J-1 reminders;
    - J+1 evaluations;
    - reports;
    - development action due dates.

    Every step is idempotent, guarded by its flag field.

## Global Constraints

- **Branch:** `feature/hr-wave2-part2-pr1`, cut from `origin/main` (`658b06a`). It carries the spec commit `5a026f6`. Worktree `.worktrees/hr-w2p2-pr1`. PR against `main`.
- **Module:** `his_hr_training` 19.0.1.0.0, license LGPL-3 like the siblings. Added to CI `MODULES`.
- **Language and fields:** English source, `i18n/fr.po`, French unaccented-ASCII comments, README in French with accents listing every setting default and its source. No `hr.employee` field is added; any added later must carry `groups=`.
- **Commits:** by `Endeavor <mohamed.bounouaa@outlook.com>`, no trailer.
- **Tests:** `TransactionCase` on a new `HisTrainingCase(HisLeaveCase)`, frozen at **2027-03-09 10:00** (Tuesday) via `cls.startClassPatcher(freeze_time("2027-03-09 10:00:00"))`. Supplier fixture: a company partner with `vat` and `his_rc` (passes `his_missing_identifiers`).
- **Test runs:** the PR 3 scripts copied from `.worktrees/hr-wave2-pr3` (`t.sh`, `run.sh`, `ci_replay.sh`, `i18n.conf`, base db `hr5_base`, volume `hr5-odoo-data`), paths changed to the new worktree. Run as `t.sh "his_hr_training" "/his_hr_training"`. Full CI replay before the PR.

## Review Focus

1. **A session that overlaps an induction session in the same room** is refused, while a cancelled session does not block the room. → Task 1 `test_room_overlap_includes_induction`.
2. **A cost above Finance's 3-quote threshold (100 000 DA) with a single proforma** is not sent without a note, the same message Finance's wizard gives. → Task 4 `test_order_follows_finance_rules`.
3. **A participant who declines the calendar invitation** stays registered, and their manager gets a replace/confirm activity. → Task 5 `test_decline_keeps_registration_and_alerts_manager`.
4. **A manager confirming or replacing someone outside their team**, or reading another team's registrations, is refused. → Task 5 `test_manager_limited_to_team`.
5. **Running the daily cron twice the same day** sends nothing twice: reminders, J-1, evaluations, report. → Task 6 `test_cron_idempotent`.

---

### Task 1: Module, settings, themes, providers and trainers, rooms, test base

**Files:**
- `his_hr_training/{__init__,__manifest__}.py`, `security/{his_hr_training_security.xml,ir.model.access.csv}`
- `models/{his_hr_training_theme,res_partner,his_supplier_document,his_hr_training_room,event_event,res_config_settings}.py`
- `data/{his_hr_training_params.xml,event_type_data.xml}` (event type `event_type_training`, noupdate)
- `views/{menus,his_hr_training_theme_views,res_partner_views,his_hr_training_room_views,res_config_settings_views}.xml`
- `tests/{__init__,common,test_setup}.py`
- CI `MODULES` (append `his_hr_training`).
- `his_hr_lifecycle/models/event_event.py`: add `_his_records_history()` and use it in the registration write filter (ruling 12).

**Interfaces:**
- **Produces:**
  - `his.hr.training.theme`: `name` (translate), `skill_ids`, `active`.
  - On `res.partner`:
    - `his_training_provider` (Selection school/htc, groups `hr.group_hr_user`);
    - `his_is_trainer` (Boolean), `his_trainer_theme_ids`, `his_trainer_cv`/`his_trainer_cv_name` (Binary attachment, groups `hr.group_hr_user`);
    - `_his_training_approval_valid(on_date) -> bool`.
  - `his.supplier.document.doc_type`: selection_add `training_approval` ("State Training Approval", ondelete cascade).
  - `his.hr.training.room`: `name`, `site`, `capacity`, `active`.
  - On `event.event`: `his_room_id`, `_check_his_room_overlap` (constraint), `his_is_training` (stored compute on `event_type_id`), `_his_records_history()`.
  - `res.company`-free settings helper `self.env["his.hr.training.plan"]._his_param(key, default) -> float|str`. Defined in Task 3; until then a module-level `_param(env, key, default)` in `models/common.py`, which Task 3 reuses.
  - Menu: HR Files > Training (Needs, Plans, Sessions, Development Plan, Room Calendar, Configuration: Themes, Providers, Trainers, Rooms). The room calendar is a calendar view of events grouped by `his_room_id` (the "shared calendar" of Δ6); trainers are searchable by theme.
  - Test base `HisTrainingCase(HisLeaveCase)`: frozen time; fixtures `school` (approved, `training_approval` valid to 2027-12-31), `htc`, `trainer` (contact of school, CV set), `theme`, `room` (capacity 10), helper `_session(**kw)` (training event 2027-03-23 09:00–17:00, kind school, cost 50 000).
- **Tests (`test_setup.py`):**
  - `test_training_type_flags_event`: `his_is_training` True, `his_is_induction` False.
  - `test_room_overlap_includes_induction`: a session overlapping an induction event in the same room → ValidationError; once the induction is cancelled, no error.
  - `test_school_approval_validity`: valid before 2027-12-31, invalid after; non-compliant → invalid.
  - `test_settings_defaults`: `_param("training_confirm_hours")` = 48.

- [ ] Write the tests and the module skeleton, run `t.sh`, then commit "[ADD] his_hr_training : socle, salles, prestataires, formateurs".

### Task 2: Needs, development actions, job request and skill-gap sources

**Files:** `models/{his_hr_training_need,his_hr_development_action,his_hr_job_request}.py`, `views/{his_hr_training_need_views,his_hr_development_action_views}.xml`, rules in `security/`, `tests/test_needs.py`.

**Interfaces:**
- **Produces:**
  - `his.hr.training.need` (ruling 17): `name`, `employee_id`, `department_id`, `headcount`, `theme_id`, `skill_id`, `priority` (urgent/high/normal), `source`, `requested_by_id`, `state`, `plan_line_id`, `job_request_id`, `development_action_id`, `company_id`, `note`; `action_validate()`, `action_cancel()`, `@api.model action_refresh_skill_gaps() -> int` (needs created).
  - `his.hr.development.action` (ruling 18), mail.thread; `action_done()`, `action_cancel()`.
  - `his.hr.job.request.action_decide()` override (ruling 17).
- **Tests:**
  - `test_employee_proposes_manager_validates`: the employee user creates a need for themself → `proposed` + an activity for the manager; creating one for someone else → AccessError/UserError; the manager's `action_validate` → `open`.
  - `test_job_request_training_creates_need`: a request decided `training` → one need, source `job_request`; deciding again creates none.
  - `test_skill_gap_refresh`: the job requires skill S at 80, the employee has S at 40 → 1 need; a second refresh → 0.
  - `test_training_action_creates_need`: kind training → need source `development`, linked both ways; kind coaching → no need.
  - `test_development_action_visibility`: the employee reads their own action, not another's; the manager cannot read an action they do not own.
  - `test_development_action_due_reminder`: an open action due today gives its owner one activity from the cron (run twice); a done one gives none.

- [ ] Tests, code, `t.sh`, then commit "[ADD] his_hr_training : besoins et plan de developpement".

### Task 3: Yearly plan, approval, budget, quarterly review

**Files:** `models/{his_hr_training_plan,his_hr_training_plan_line}.py`, `data/his_hr_training_cron.xml`, `views/his_hr_training_plan_views.xml`, `tests/test_plan.py`.

**Interfaces:**
- **Produces:**
  - `his.hr.training.plan` (ruling 19): `company_id`, `year`, `budget`, `currency_id`, `line_ids`, `state`, `estimated_total`, `committed_amount` (ruling 6, non-stored), `remaining`, `head_approved_by_id`, `director_approved_by_id`, `decision_due`, `reminded`, `escalated`, `refusal_reason`.
  - Methods: `action_submit()`, `action_approve()`, `action_refuse(reason)`, `action_reset()`, `_his_param(key, default)`, `_cron_his_training(now=None)` (Task 3 handles plan deadlines and the quarterly review; the later tasks add their steps by calling their own `_his_cron_*` methods from it).
  - `his.hr.training.plan.line`: `plan_id`, `name`, `theme_id`, `need_ids` (o2m on `plan_line_id`), `quarter`, `provider_kind` (school/htc/inhouse), `headcount`, `estimated_cost`, `outside_plan`, `session_ids`; `action_create_session() -> event.event`.
- **Tests:**
  - `test_submit_over_budget_refused`.
  - `test_both_approvals_needed`: head approves → still submitted; director approves → approved; the training user cannot approve.
  - `test_line_after_approval_is_outside_plan`.
  - `test_plan_deadline_reminder_then_escalation`: cron at due → an activity for the missing approver; the next day → an activity for the director holder; a third run → nothing new.
  - `test_quarterly_review_activity`: cron frozen at 2027-04-01 → one activity for the training holder; a second run that day → none.
  - `test_committed_counts_confirmed_training_orders` (uses Task 4's helper, so it is written in Task 4).

- [ ] Tests, code, `t.sh`, then commit "[ADD] his_hr_training : plan annuel, budget, revue trimestrielle".

### Task 4: Sessions, documents gate, exceptions, purchase order, service attestation

**Files:** `models/{event_event,his_hr_training_document,purchase_order}.py`, `wizards/{his_hr_training_order,his_hr_training_reason}.py` (+ views), `data/product_data.xml` (`product_training_service`), `views/event_event_views.xml` (Training tab, file tab, status bar), `tests/{test_session,test_order}.py`.

**Interfaces:**
- **Produces:**
  - On `event.event`:
    - fields: `his_plan_line_id`, `his_theme_id`, `his_provider_kind`, `his_provider_id`, `his_trainer_id`, `his_cost`, `his_currency_id`, `his_training_state`, `his_document_ids`, `his_missing_documents` (Text compute), `his_exception_reasons` (Text compute), `his_exception_due`, `his_exception_head_by_id`, `his_exception_director_by_id`, `his_exception_reminded`, `his_exception_escalated`, `his_refusal_reason`, `his_order_id`, `his_order_due`, `his_order_reminded`, `his_order_escalated`.
    - methods: `action_his_collect_documents()`, `action_his_request_documents()` (mail to provider listing the missing items), `action_his_check()`, `action_his_approve_exception()`, `action_his_refuse(reason)`, `action_his_cancel()`, `action_his_request_order()` (opens the wizard), `_his_try_confirm()`, `_his_missing_document_kinds() -> list[str]`, `_his_exception_list() -> list[str]`.
  - `his.hr.training.document`: `event_id`, `kind` (proforma/technical_sheet/trainer_cv/approval/other), `file`, `file_name`.
  - On `purchase.order`: `his_training_event_id`, `_his_may_certify_service` override (ruling 8), and a `write` override calling `_his_try_confirm()` on the linked session when `state` changes.
- **Tests (`test_session.py`):**
  - `test_documents_gate`: a school session without a technical sheet stays in `documents` with "Technical Sheet" in the missing list; the trainer CV and the approval count from file; an expired approval blocks.
  - `test_in_plan_goes_ready`.
  - `test_exception_reasons`: three cases (no plan line, over tolerance, over budget), and in-house cost 0 → no cost reason.
  - `test_exception_needs_both_and_deadline`: as in Task 3, with `his_exception_due` 72 h after the check.
  - `test_refuse_needs_reason_and_reopens_needs`.
  - `test_state_only_by_methods`: a direct write of `his_training_state` → UserError.
- **Tests (`test_order.py`):**
  - `test_order_sent_to_finance`: from `ready`, the wizard (criterion quality) gives an RFQ with one service line at 50 000, the proforma attached, `his_sent_to_finance_on` set, `his_chosen_by_id` = the training user, an activity for the Finance user due 2027-03-11 10:00.
  - `test_order_follows_finance_rules`: cost 150 000 with no note → UserError; with a note → sent; a provider without NIF → UserError.
  - `test_order_late_reminder_then_head`.
  - `test_confirmed_order_confirms_session`: PO confirmed by Finance, room set, registrations confirmed → `confirmed`.
  - `test_committed_counts_confirmed_training_orders`.
  - `test_training_user_attests_service`.
  - `test_inhouse_session_needs_no_order`.

- [ ] Tests, code, `t.sh`, then commit "[ADD] his_hr_training : sessions, pieces, exceptions, bon de commande".

### Task 5: Participants, manager confirmation, invitations, acknowledgement

**Files:** `models/{event_registration,calendar_attendee}.py`, `wizards/his_hr_training_replace.py` (+ view), registration views (training list with confirm/replace buttons, "My team's training" menu for managers), rules, `tests/test_participants.py`.

**Interfaces:**
- **Produces:**
  - On `event.registration`: `his_need_ids`, `his_confirm_state`, `his_confirm_due`, `his_confirm_reminded`, `his_confirm_escalated`, `his_confirmed_by_id`, `his_ack` (compute), `his_ack_reminded`.
  - Methods: `action_his_confirm()`, `action_his_replace(employee)`.
  - On `event.event`: `his_invited_on`, `his_j1_sent`, `action_his_register_needs(needs)`, `_his_ask_managers(registrations)`, `_his_send_invitations()`.
  - `calendar.attendee.write` override (ruling 11).
- **Tests:**
  - `test_ready_asks_each_manager_once`: two participants of one manager → one activity, both pending, due +48 h.
  - `test_manager_confirms_and_replaces`.
  - `test_manager_limited_to_team`.
  - `test_confirmation_reminder_then_training_holder`.
  - `test_invitation_on_confirmed`: one calendar event with every participant's partner, `his_invited_on` set; a late registration is added.
  - `test_ack_reminder_after_48h_once`.
  - `test_decline_keeps_registration_and_alerts_manager`.
  - `test_j1_reminder_once`.
  - `test_employee_reads_own_registration_only`.

- [ ] Tests, code, `t.sh`, then commit "[ADD] his_hr_training : participants, confirmation, invitations".

### Task 6: Attendance, evaluation, report, certificates, close

**Files:**
- `models/{event_registration,event_event,hr_resume_line}.py`
- `data/{survey_training_evaluation.xml,his_hr_training_document_data.xml}`
- `report/training_reports.xml` (evaluation report + attendance sheet with the survey's QR code)
- `tests/test_close.py`.

**Interfaces:**
- **Produces:**
  - On `event.registration`: `his_no_show`, `his_evaluation_input_id`, `his_certificate_file`, `his_certificate_name`, `his_certificate_doc_id`, `his_no_certificate`, `his_cost_share`.
  - On `event.event`: `his_evaluation_survey_id`, `his_evaluations_sent`, `his_report_attachment_id`, `action_his_mark_done()`, `action_his_close()`, `_his_send_evaluations()`, `_his_make_report()`, `_his_report_data() -> dict` (keys `attendance_rate`, `response_rate`, `questions` [(title, average)], `score`, `comments`).
  - `hr.resume.line.his_certificate_doc_id`.
- **Tests:**
  - `test_attendance_writes_history_and_closes_needs`.
  - `test_no_show_flagged_and_manager_told`, plus `test_no_show_on_leave_not_reported`.
  - `test_evaluation_sent_day_after`: frozen at 2027-03-24, one answer per attendee and none for the no-show.
  - `test_report_figures`: two answers (scores 5,4,… and 3,3,…), averages and rates checked, PDF attached, head activity and director notified.
  - `test_report_early_when_all_answered`.
  - `test_certificate_filed_visible_to_employee`: a document of the certificate type, readable by the employee user and linked on the resume line.
  - `test_close_requirements_and_cost_share`: blocked without the report or a certificate; with them, `closed`, the service attested, the cost share 25 000 each for two attendees.
  - `test_cron_idempotent`.

- [ ] Tests, code, `t.sh`, then commit "[ADD] his_hr_training : presence, evaluation a chaud, rapport, attestations".

### Task 7: README, translations, access sweep, CI replay, final review, PR, staging

- [ ] **README:** French, with accents. Covers the process, the roles, every setting with its default and source (spec §6.6), and known limits.
- [ ] **Translations:** `i18n/fr.po` from an export of the module on the test base. Append, never replace, for modules whose export depends on what is installed.
- [ ] **POS:** `tests/test_access.py::test_pos_cashier_still_loads_employees`: a user with only `point_of_sale.group_pos_user` reads `hr.employee` public fields without error.
- [ ] **Lint:** ruff check and format, pylint-odoo on the module.
- [ ] **CI replay:** the full replay (`ci_replay.sh`) must be green, with the counts recorded.
- [ ] **Review:** one fresh opus reviewer on the whole branch against the spec and this plan. Fix each Critical/Important finding RED→GREEN; list the deferred minors in the PR body.
- [ ] **PR:** push, open the PR against main (body: rulings, deferred minors, staging steps), merge when CI is green.
- [ ] **Staging:** `odoo-upgrade his_hr_training --install` on 169.58.77.161, then a smoke on [FICTIF] accounts: theme, room, school with approval, plan approved by head + director, session → documents → ready → order sent to Finance → Finance confirms → manager confirms → invitation → attended → certificate → report → close.
- [ ] Update memory `his-hr-wave2.md` (part 2 state).
