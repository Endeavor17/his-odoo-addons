# HR Wave 1, PR 3: staff recruitment and the public endpoint

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new module, `his_hr_recruitment`. A manager requests a job, the HR Manager checks it against the headcount plan, and the director decides anything outside the plan. Talent Acquisition publishes the job to a versioned public endpoint that the website calls. Candidates apply there. The requester keeps or rejects each CV, and the candidates kept book an interview slot through a personal link. The recruiter and the manager evaluate on one shared survey. The salary is checked against the grid, the person is matched in the register, and the candidate accepts the offer online, which starts the PR 2 hiring. The same PR also renders every HR task summary in the language of the person it is assigned to, and takes eight of the cheap minors deferred from PR 2.

**Architecture:** The applicant is Odoo's `hr.applicant`, on jobs flagged "Staff Recruitment". Our process runs on our own state field (`his_state`), never on `hr.recruitment.stage`: a new stage with an empty `job_ids` would appear in the Campus+ stage bar (core ORs unscoped stages into every job; see the comment above `campus_visible_stage_ids` in `campus_teacher_management/models/hr_applicant.py`). One personal-link page per applicant (`/his/hr/candidate/<token>`) serves the three things a candidate does after applying: book a slot, answer the offer, give talent-pool consent. Acceptance calls `his.hr.hiring._his_create_from_vals(vals)` (PR 2) with the person already matched. The public endpoint copies the Campus+ hardening pattern into its own controller, with no import from Campus+.

**Tech Stack:** Odoo 19 Community (`odoo:19.0@sha256:dd9013e669caaa23d26765dc55814655eaeecca7cfc2c265dbabae913bce22fd`), Python, QWeb (backend views, offer PDF, one public page), `hr_recruitment`, `hr_recruitment_survey`, `calendar`, `survey`.

**Spec:** `docs/superpowers/specs/2026-11-29-hr-wave1-design.md`, section 6.4 (all of it), 6.2 (Executive Director: "exceptions only"; CV retention), 6.5, section 7 step 3, section 8 (Campus+ fields on every applicant). PR 1 and PR 2 plans: `docs/superpowers/plans/2026-11-29-hr-wave1-pr1-core-and-departure.md`, `docs/superpowers/plans/2026-11-30-hr-wave1-pr2-hiring-and-induction.md` (their interfaces are used as they are).

## Rulings (decided without asking, per Mohamed's instruction; he reviews them at the end)

1. **No new recruitment stages.** The staff process is `hr.applicant.his_state`, with its own kanban under "HR Files > Recruitment". Native `stage_id` stays untouched. Reason: unscoped stages leak into the Campus+ stage bar, and jobs are created at run time, so scoped stages cannot be set in data.
2. **Director group in the core, new catalogue role.** `his_hr_dossier.group_hr_director` "Executive Director (HR)" implies `base.group_user` only. It goes to a new catalogue role, `role_hr_director`, in `his_hr_roles.xml`, because `role_executive_director` is `noupdate` with `forcecreate="0"`: an edit there would never reach staging. Put both roles on the director position.
3. **Opinions are their own records.** `his.hr.job.request.opinion` (author, body). A record rule lets the author read their own opinion and the director read all of them. Fields with `groups=` would let the HR Manager read Talent Acquisition's opinion, because `group_hr_head` implies `group_hr_talent`. "In parallel, only the director reads them" (W2-06 Δ3) is honoured this way.
4. **Request window.** It lives in two company dates, `his_hr_request_window_start` and `_end`. Empty means closed: until HR opens it, only replacement or urgent requests are accepted ("nothing approved by default").
5. **In plan means a plan line exists for this year and job, and it has room.** Room = `planned >= employees on the job + headcount of other approved requests of the year that are still open + this headcount`. A request without an existing job is outside the plan.
6. **The request's salary range is information. The grid decides.** The decision records the range and budget on the request and on the job. The offer is compared with `his.hr.salary.grid` only. No grid line means a director exception.
7. **Screening questions are the job's native applicant properties** (`hr.job.applicant_properties_definition`, types char, text, boolean, integer, float, selection, date). HR edits them in Odoo's own widget. The endpoint lists them and requires an answer to each, booleans included. No new model.
8. **Staff applicants never get a contact through the core email inverse.** `_inverse_partner_email` is skipped for them, because core finds a partner by email and then renames it with the typed name: the lesson from `campus_identity_bridge`. The applicant keeps its own name, email and phone. The register is touched only at "candidate + salary validated".
9. **Our own applicant identity fields**, `his_staff_person_id` and `his_staff_suggested_person_id`, so they never collide with `campus_identity_bridge`'s `his_person_id` and `his_person_candidate_id` on the same model.
10. **One matcher.** The match-or-create logic of `his.hr.hiring._his_link_person` moves into `his.hr.hiring._his_match_person(name, email, phone, confirmed_new) -> (person, suggested)`, used by the hiring and by the applicant.
11. **An internal candidate who is an active employee is never hired.** Once validated, the applicant goes to `mobility`: HR Administration gets a task "Change the job of <name> (internal mobility)". The offer and the hiring are skipped, because a second `hr.employee` is refused anyway, and W2-09 owns mobility.
12. **The application form is a short form on the booking page**: degree (native `type_id`), availability (native `availability`), date of birth and address (new fields, `groups="hr.group_hr_user"`).
13. **Evaluation:** one survey per evaluator (recruiter = job `user_id`, else the Talent Acquisition holder; manager = the requester), with `applicant_id` set. The survey is the job's `survey_id` (native field of `hr_recruitment_survey`), else our default survey. After their survey is done, each evaluator records Approve or Refuse. "Daily reminders after 24 h" becomes: from the day after the interview, one reminder email a day to each evaluator who has not finished.
14. **The offer is answered on the candidate page, not by acknowledgement.** The page has Accept and Decline. The answer is logged in the chatter with the time and the client address, and the offer PDF is attached to the applicant. The contract itself is still signed by acknowledgement in PR 2.
15. **The endpoint body is JSON**: the CV is base64 inside it. Route cap `max_content_length` 8 MiB. CV cap `his_hr.api_max_cv_mb`, default 5 MB, checked on the decoded bytes, PDF only (magic bytes). Rate counting uses a small log model, `his.hr.api.request`, so rejected calls count too. The daily job deletes rows older than 30 days. No honeypot (the spec does not list one).
16. **A duplicate application** (same normalised email, same job, an application still open) answers `201` with `duplicate: true` and creates nothing. The caller learns nothing it did not send.
17. **The director deadline.** Reminder `his_hr.director_reminder_days` (7) before the due date. At the due date, a task for the HR Manager (escalation: no wait without an escalation).
18. **The offer wait.** Reminder email at J+3. When the link expires (`his_hr.ack_expiry_days`), a task for Talent Acquisition.
19. **CV retention** (W2-06 Δ10). A refused or declined staff applicant is listed for Talent Acquisition (one task, "Retention over: delete the CV of <name>") once `refuse_date + his_hr.cv_retention_months` has passed: 6 months without pool consent, 24 with it. Both values are labelled "to confirm by legal". Nothing is deleted automatically.
20. **Task language.** Every HR task summary is rendered in the assignee's language through `user._his_lang_env()._(...)` (Odoo 19 `Environment._` picks the module from the caller). The closable summaries keep their PR 2 `_his_summary_*` methods, because closing has to recompute the same text.

## Global Constraints

- Branch `feature/hr-wave1-pr3` in worktree `.worktrees/hr-wave1-pr3`, cut from `origin/main` at `eb99b73`. PR against `main`, never stacked.
- Versions: `his_hr_recruitment` 19.0.1.0.0 (new). `his_hr_dossier` 19.0.1.2.0 and `his_hr_lifecycle` 19.0.1.2.0: both are installed on staging, so only add fields and data (no migration script needed).
- `his_hr_recruitment` depends on `his_hr_lifecycle`, `hr_recruitment`, `hr_recruitment_survey`, `calendar` and `his_person_core`. **Never** on `campus_*` or `insite_*`. Added to `MODULES` in `.github/workflows/ci.yml`.
- English source strings with `i18n/fr.po`, including the model names of every new `_inherit` (`hr.applicant`, `hr.job`, `survey.user_input` if extended, `res.company`, `his.hr.hiring`). French unaccented-ASCII code comments. No ACL on `base.group_user` for `his_` models.
- Parameters (`ir.config_parameter`, `noupdate="1"`, in `his_hr_recruitment/data/his_hr_recruitment_params.xml`, shown in a "Recruitment" block of the HR Files settings): `his_hr.director_decision_days` 30, `his_hr.director_reminder_days` 7, `his_hr.cv_review_days` 2, `his_hr.cv_escalation_days` 4, `his_hr.offer_reminder_days` 3, `his_hr.internal_seniority_months` 12, `his_hr.cv_retention_months` 6 and `his_hr.cv_retention_pool_months` 24 (both "to confirm by legal"), `his_hr.api_allowed_origins` "", `his_hr.api_rate_ip` 20, `his_hr.api_rate_email` 3, `his_hr.api_rate_window_minutes` 60, `his_hr.api_max_cv_mb` 5.
- Mail templates and surveys are `noupdate="1"`, and every template sets `use_default_to` False (PR 1 trap).
- Commits by Endeavor, **no `Co-Authored-By` trailer**, no "Generated with" line in the PR body. Messages: `[IMP] his_hr_dossier : ...`, `[IMP] his_hr_lifecycle : ...`, `[ADD] his_hr_recruitment : ...`, `[IMP] his_role_catalogue : ...`.
- Docker is a snap: pipe output through `| cat > file`, never into `head`. Scripts live in the worktree root, not in a dot dir.

**Test command:** the PR 2 `odoo.sh`, copied from `~/odoo-test-scripts/hr-wave1/` with `WT` and `W` pointed at this worktree and its workspace `.superpowers/sdd/2026-11-30-hr-wave1-pr3-recruitment`. The base line gains `hr_recruitment,hr_recruitment_survey`. It still does **not** install `his_role_catalogue`. The run uses `-i his_hr_dossier,his_hr_lifecycle,his_hr_recruitment` and `--test-tags /his_hr_dossier,/his_hr_lifecycle,/his_hr_recruitment`. Pass = `0 failed, 0 error(s) of N tests` with N above PR 2's count. Write a whole task, then run once.

## Review Focus

1. **A staff applicant on a database that also runs Campus+**: the applicant keeps `campus_hiring_state == "not_selected"`, gets no `his_person_id` from `campus_identity_bridge`, creates no `campus.submission`, and its contact is never renamed. The same flow passes without Campus+ (local base). → Task 3 test `test_staff_applicant_never_triggers_campus`.
2. **Two candidates book the same slot at the same moment**: exactly one wins. The other gets the page again with "this slot was just taken" and the remaining slots, never a server error. → Task 4 test `test_slot_taken_twice`.
3. **The candidate accepts but the hiring cannot start** (person became an employee meanwhile, a hiring is already under way): the page still thanks the candidate, the applicant is `accepted` with `his_hiring_error`, and HR Administration gets a task. → Task 6 test `test_acceptance_hiring_failure_kept`.
4. **Hostile endpoint input**: a disallowed origin, a non-JSON body, a missing required screening answer, a CV that is an executable renamed `.pdf`, a CV over the cap, the 4th call for one email inside the window, `pool_consent` absent (not just false), a job that is unpublished or closed. Each gets its status (403, 400, 422, 422, 413, 429, 422, 404) and a generic message, and none creates an applicant. → Task 7 tests.
5. **An internal candidate** (an active employee applying): seniority is computed from their first contract, they are listed first, and validation sends them to `mobility` with no offer and no hiring. → Task 3 and Task 6 tests.

---

### Task 1: Task language, director role, cheap PR 2 minors

**Files:**
- Modify: `his_hr_dossier/models/res_company.py` (role `director`: field `his_hr_director_user_id`, fallback group `group_hr_director`), `models/res_config_settings.py`, `views/res_config_settings_views.xml`, `security/his_hr_dossier_security.xml` (group), `models/res_users.py` (new, `_his_lang_env`), `models/his_hr_document.py` (`action_accept` restricted to `group_hr_admin`, minor l), `models/his_hr_document.py` retention summary, `models/__init__.py`, `__manifest__.py`, `i18n/fr.po`, `tests/test_roles.py`, `tests/test_documents.py`
- Modify: `his_hr_lifecycle/models/his_hr_hiring.py`, `models/his_hr_departure.py`, `models/his_hr_contract_review.py`, `models/his_hr_cnas_reduction.py`, `models/his_hr_deadline.py` (every `summary=` / `_his_task(...)` built with `_()` goes through the assignee), `controllers/hiring_upload.py` (minor k), `views/his_hr_hiring_views.xml` ("Mark Done" button), `__manifest__.py`, `i18n/fr.po`, `tests/test_hiring_signature.py`, `tests/test_hiring.py`, `tests/test_hiring_upload.py`, `tests/test_induction.py`, `tests/test_asset_handover.py`, `tests/test_departure.py`
- Modify: `his_role_catalogue/data/his_hr_roles.xml` (`role_hr_director`), `i18n/fr.po`, `tests/test_catalogue.py`

**Interfaces:**
- `res.users._his_lang_env() -> Environment`: `self.env(context=dict(self.env.context, lang=self.lang or self.env.lang))`. Call sites write `user._his_lang_env()._("...", args)`.
- `res.company._his_hr_user("director")`. Group `his_hr_dossier.group_hr_director`. Catalogue role `role_hr_director`, "Executive Director (HR)", description "Decides recruitment requests outside the plan and salary exceptions."
- `his.hr.hiring._his_match_person(name, email, phone, confirmed_new) -> tuple[his.person, his.person]` (`@api.model`, sudo): returns `(person, empty)` when created, `(empty, suggested)` on a match. `_his_link_person` is rewritten on it, with no behaviour change.
- `his.hr.hiring.action_mark_done()` (`group_hr_admin`): `signed` with an employee, no setup error and no asset line goes to `done` (minor e).
- Minors taken:
  - **(a)** No reminder mail once the upload link has expired. The admin escalation still runs.
  - **(b)** Enrolment closes the "no induction cohort" task.
  - **(c)** The cohort search skips events of another company and events in a `pipe_end` stage.
  - **(d)** A rehire takes the hiring's company.
  - **(e)** "Mark Done" for a hiring without assets.
  - **(f)** Cancelling a hiring cancels its pending contract acknowledgement.
  - **(j)** The departure lists only free asset lines that were handed over (`handed_on` set).
  - **(k)** A second photo, or an upload onto an accepted document, is listed as refused with its reason (`photo_kept`, `accepted`).
  - **(l)** `action_accept` on documents is for HR Administration only.

- [ ] **Step 1: Write the failing tests**
  - `test_hiring_signature.py`: `test_setup_tasks_in_assignee_language`. Activate `fr_FR`, load the lifecycle and dossier French terms (`_load_module_terms`), set `it_user`, `payroll_user`, `attendance_user` and `manager_user` to `fr_FR`, sign from a `lang="en_US"` context. Assert the four activity summaries equal the French `msgstr` (e.g. starts with "Badge, comptes et equipement" per `fr.po`), and that an `en_US` assignee gets the English text.
  - `test_departure.py`: `test_departure_tasks_in_assignee_language` (same set-up, IT and payroll tasks of `action_register`).
  - `test_roles.py`: `test_role_holder_fallback_director`. `his_role_catalogue/tests/test_catalogue.py`: `test_hr_roles_grant_their_group` extended to `role_hr_director`.
  - `test_documents.py`: `test_talent_cannot_accept_document` (`AccessError` as `talent_user`).
  - `test_hiring.py`: `test_no_reminder_after_link_expired` (a), `test_cancel_voids_contract_ack` (f), `test_mark_done_without_assets` (e).
  - `test_induction.py`: `test_enrolment_closes_no_cohort_task` (b), `test_cohort_of_other_company_skipped` (c).
  - `test_hiring_signature.py`: `test_rehire_takes_hiring_company` (d).
  - `test_asset_handover.py`: `test_departure_skips_items_never_handed_over` (j).
  - `test_hiring_upload.py`: `test_second_photo_and_accepted_doc_reported` (k).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Translate the new and moved terms in both `fr.po` files before running, because the language test reads the `msgstr`.
- [ ] **Step 4: Run.** Expected: PASS, every PR 1 and PR 2 test included.
- [ ] **Step 5: Commit** `[FIX] his_hr_dossier, his_hr_lifecycle : taches dans la langue de la personne assignee, role Directeur RH, petits correctifs de la PR 2`.

---

### Task 2: Module, job request, plan, grid, director decision, publishing

**Files:**
- Create: `his_hr_recruitment/__init__.py`, `__manifest__.py`, `README.md` (filled in Task 8), `models/__init__.py`, `models/his_hr_job_request.py`, `models/his_hr_job_request_opinion.py`, `models/his_hr_job_description.py`, `models/his_hr_headcount_plan.py`, `models/his_hr_salary_grid.py`, `models/hr_job.py`, `models/res_company.py`, `models/res_config_settings.py`, `security/his_hr_recruitment_security.xml`, `security/ir.model.access.csv`, `data/his_hr_recruitment_params.xml`, `data/his_hr_recruitment_cron.xml`, `data/job_description_data.xml` (one placeholder version), `data/recruitment_mail_templates.xml`, `views/his_hr_job_request_views.xml`, `views/his_hr_plan_grid_views.xml`, `views/hr_job_views.xml`, `views/res_config_settings_views.xml`, `views/menus.xml`, `i18n/fr.po`, `tests/__init__.py`, `tests/common.py`, `tests/test_job_request.py`
- Modify: `.github/workflows/ci.yml` (`MODULES` += `his_hr_recruitment`)

**Interfaces:**
- `his.hr.job.description` ("Job Description Template"): `version` (Integer, readonly, next number on create), `body` (Html, required), `active`. `_his_current()` returns the highest active version.
- `his.hr.headcount.plan`: `year` (Integer, default this year), `job_id` (required), `planned` (Integer). Unique (`year`, `job_id`). `his.hr.salary.grid`: `job_id` (required, unique), `wage_min`, `wage_max` (Monetary, company currency, min <= max constraint). Both are writable by `group_hr_head` and readable by `group_hr_talent` and `group_hr_director`.
- `his.hr.job.request` (`mail.thread`, `mail.activity.mixin`):
  - `job_title` (required), `job_id` (optional), `department_id`, `requester_id` (`res.users`, default the current user), `headcount` (default 1), `reason` (Selection `plan` "Planned position", `outside` "Outside the plan", `replacement`, `urgent`), `description` (Html, default `_his_current().body`), `description_version_id`, `logistics` (Text).
  - `interview_notes` (Html, written by Talent Acquisition), `opinion_ids`.
  - `in_plan` (computed, ruling 5), `salary_min`, `salary_max`, `budget` (Monetary, `groups="his_hr_dossier.group_hr_head,his_hr_dossier.group_hr_director"`).
  - `decision` (Selection `recruit|training|mobility|reorganisation|refuse`), `decision_note` (Html), `decided_by_id`, `decided_on`, `director_due` (Date).
  - `state` (Selection `draft|submitted|director|approved|refused|other|cancelled`).
- Methods:
  - `action_submit()`, by the requester or HR: refused outside the company window unless `reason in (replacement, urgent)` (ruling 4). Activity for Talent Acquisition "Interview <requester> about the request <job_title>".
  - `action_check_plan()`, `group_hr_head`, on `submitted`: `in_plan` leads to `_his_approve()`. Otherwise it sets `state=director` and `director_due = today + director_decision_days`, with an activity for `_his_hr_user("director")`.
  - `action_decide()`, `group_hr_director`, on `director`: needs `decision` and `decision_note`. `recruit` leads to `_his_approve()`, `refuse` to `refused`, anything else to `other`. Each one emails the requester the decision and the note (`mail_template_request_decision`).
  - `_his_approve()`: creates the `hr.job` (name = `job_title`, `department_id`, `description`) when `job_id` is empty, else updates its description. Sets `his_staff`, `his_request_id`, `his_requester_id`, adds `headcount` to `no_of_recruitment`, and adds the requester to the job's `interviewer_ids`. `state=approved`, and the requester is emailed.
  - Daily `_cron_director_deadlines(today=None)`: ruling 17, each step once (`director_reminded`, `director_escalated`).
- `his.hr.job.request.opinion`: `request_id` (cascade), `author_id` (default the user, readonly), `role` (Selection `talent|head`, from the author's groups), `body` (Html, required). Rules: `group_hr_talent` reads and writes where `author_id = user.id`, and `group_hr_director` reads all.
- `hr.job` (`_inherit`):
  - `his_staff` (Boolean "Staff Recruitment"). A constraint refuses it on `campus_teacher_management.job_campus_teacher` when that xmlid exists (`raise_if_not_found=False`).
  - `his_request_id`, `his_requester_id`, `his_salary_min`, `his_salary_max` (read-only, from the decision), `his_pool_checked` (Boolean "Talent pool and internal candidates checked"), `his_published` (readonly), `his_closing_date`.
  - `action_his_publish()` (`group_hr_talent`) is refused unless `his_staff` and `his_pool_checked`. `action_his_unpublish()`. `_his_open_domain() -> list` (staff, published, active, closing date empty or >= today) is the endpoint's job filter.
- Security: requests are read and written by every HR group. `group_hr_team_manager` reads and creates where `requester_id = user.id` (draft only for writing). `group_hr_director` reads where `state in (director, approved, refused, other)` and `decision` set or state `director`.

- [ ] **Step 1: Write the failing tests** in `test_job_request.py` (`HisRecruitmentCase` in `tests/common.py` extends `HisHiringCase` with `talent_user`, `director_user`, a staff job with a grid line and a plan line, window open):
  - `test_window_closed_refuses_planned_request` (window empty: `plan` refused, `replacement` accepted)
  - `test_in_plan_is_approved_by_head` (job created, `his_staff` set, requester in `interviewer_ids`, `no_of_recruitment` +1)
  - `test_plan_full_goes_to_director` (planned 1, one active employee on the job)
  - `test_no_plan_line_goes_to_director`
  - `test_director_refusal_notifies_requester` (one mail to the requester with the note)
  - `test_director_other_solution_closes`
  - `test_opinions_hidden_between_authors` (the head cannot read the talent opinion; the director reads both)
  - `test_director_reminder_and_escalation_once`
  - `test_publish_needs_pool_check`
  - `test_campus_job_cannot_be_staff` (skipped when the Campus+ job xmlid is absent)
  - `test_manager_sees_only_own_requests`
  - `test_yearly_needs_counts_approved_headcount`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** A stored `year` (from `create_date`) on requests, and a "Yearly Needs" pivot/list action (approved requests by year, department and job, summing `headcount`) for W2-06 Δ5 and p.1 Δ13. Menus under "HR Files > Recruitment": Job Requests, Yearly Needs, Staff Jobs (staff `hr.job`), Applications (Task 3), Interview Slots (Task 4), Configuration > Headcount Plan, Salary Grid, Job Description Templates.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[ADD] his_hr_recruitment : demande de poste, plan d'effectifs, grille, decision du directeur, publication`.

---

### Task 3: Staff pipeline and CV review

**Files:**
- Create: `his_hr_recruitment/models/hr_applicant.py`, `views/hr_applicant_views.xml`, `tests/test_pipeline.py`
- Modify: `data/recruitment_mail_templates.xml` (`mail_template_applicant_received`, `mail_template_applicant_refused`, `mail_template_applicant_book`), `data/his_hr_recruitment_cron.xml`, `security/*`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `hr.applicant` (`_inherit`):
  - `his_is_staff` (related `job_id.his_staff`, stored).
  - `his_state` (Selection `review` "CV Review", `kept` "Shortlisted", `interview` "Interview Booked", `evaluation`, `salary` "Salary Proposal", `validation` "Awaiting HR Manager", `exception` "Awaiting Director", `validated`, `mobility` "Internal Mobility", `offer` "Offer Sent", `accepted`, `declined`, `refused`; empty for non-staff applicants).
  - `his_review_since` (Date), `his_review_reminded`, `his_review_escalated`.
  - `his_employee_id` (`hr.employee`, internal candidate, `groups="hr.group_hr_user"`), `his_seniority_months` (computed from the employee's earliest `contract_date_start`, sudo), `his_internal` (stored Boolean, for the "internal first" ordering), `his_pool_consent` (Boolean), `his_source` (Char), `his_birthdate`, `his_address` (`groups="hr.group_hr_user"`).
  - `his_token` (`groups="base.group_system"`), `his_token_expires_on`, `his_candidate_url` (computed, `groups="base.group_system"`).
- `applicant._his_recruiter() -> res.users`: `job_id.user_id` if active, else `_his_hr_user("head")` (there is no Talent Acquisition holder field; the head holds the group).
- `applicant._his_send_link(template_xmlid)`: new token, expiry `today + his_hr.ack_expiry_days`, then the mail. `his_candidate_url` = `<web.base.url>/his/hr/candidate/<token>` (the page itself comes in Task 4). Template `mail_template_applicant_book` is created in this task.
- `create`: on a staff job, `his_state=review` and `his_review_since=today`. `his_employee_id` is set when `email_from` matches an active employee's work or private email (case-insensitive). The candidate gets `mail_template_applicant_received`, and the requester (`job_id.his_requester_id`, else `_his_hr_user("head")`) gets a task "Keep or reject the CV of <name>" due today + `cv_review_days`.
- `_inverse_partner_email` skips staff applicants (ruling 8).
- `action_his_keep()` / `action_his_reject(reason_id)`: by the requester, `group_hr_talent` or `group_hr_head`, on `review`. Keeping goes to `kept` and sends the booking link (`_his_send_link("mail_template_applicant_book")`). Rejecting goes to `_his_refuse(reason)`. Both close the review task.
- `_his_refuse(reason)`: `his_state=refused`, core `refuse_reason_id` and `active=False`, refuse date, and `mail_template_applicant_refused`, which asks for talent-pool consent through the candidate link when `his_pool_consent` is False. Then `_his_next_candidate_check()`: when no other active applicant of the job is in `kept`..`validated`, `_his_recruiter()` gets a task "No candidate left for <job>: pick the next one or republish".
- Daily `_cron_cv_review(today=None)`: J+`cv_review_days` sends one reminder to the requester (mail), and J+`cv_escalation_days` gives one task to `_his_hr_user("head")`.
- A refuse-reason wizard (`his.hr.applicant.refuse.wizard`, `reason_id` required, a domain on core `hr.applicant.refuse.reason`).

- [ ] **Step 1: Write the failing tests** in `test_pipeline.py`:
  - `test_staff_applicant_starts_in_review` (state, requester task, acknowledgement mail)
  - `test_staff_applicant_never_triggers_campus` (Review Focus 1: an existing partner with the same email keeps its name; `partner_id` empty; when the fields exist, `campus_hiring_state == "not_selected"` and `his_person_id` empty; when `campus.submission` exists, its count is unchanged; and no `his.person` is created)
  - `test_non_staff_applicant_untouched` (`his_state` empty, core partner behaviour kept)
  - `test_keep_sends_booking_link`
  - `test_reject_notifies_and_asks_pool_consent`
  - `test_review_reminder_and_escalation_once` (day 2: one mail; day 4: one head task; day 5: nothing new)
  - `test_internal_candidate_seniority` (Review Focus 5: an employee whose contract started 13 months ago gives `his_internal` True and `his_seniority_months >= 12`)
  - `test_last_candidate_refused_tells_talent`
  - `test_stranger_manager_cannot_keep` (another Team Manager gets `AccessError`).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Kanban grouped by `his_state` (`group_expand` on every state), cards with an "Internal" badge, default order `his_internal desc, create_date`. On the form: a "Staff Recruitment" page with the buttons, the screening answers (native properties) and the CV (native attachments).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[IMP] his_hr_recruitment : candidatures du personnel, tri des CV par le demandeur, relances`.

---

### Task 4: Interview slots and the candidate page

**Files:**
- Create: `his_hr_recruitment/models/his_hr_interview_slot.py`, `controllers/__init__.py`, `controllers/candidate.py`, `views/his_hr_interview_slot_views.xml`, `views/candidate_templates.xml`, `tests/test_slots.py`
- Modify: `models/hr_applicant.py`, `data/recruitment_mail_templates.xml` (`mail_template_interview_confirmed`, `mail_template_interview_reminder`), `data/his_hr_recruitment_cron.xml`, `security/*`, `__init__.py`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `his.hr.interview.slot`: `job_id` (required), `start` (Datetime, required), `duration` (Float hours, default 1), `stop` (computed stored), `interviewer_ids` (`res.users`, default the current user), `state` (`free|booked|done|no_show|cancelled`), `applicant_id`, `calendar_event_id`, `reminded` (Boolean). Unique (`job_id`, `start`). Created by the requester (their own jobs) and by Talent Acquisition.
- Consumes `applicant._his_send_link(template_xmlid)` (Task 3).
- `slot._his_book(applicant) -> bool`: locks the row (`SELECT ... FOR UPDATE`), returns False unless `free` and in the future. Sets `booked` and `applicant_id`, creates the `calendar.event` (attendees = interviewers' partners, `applicant_id` set, so it shows in the native meetings smart button), applicant `his_state=interview`, the confirmation mail to the candidate, and Task 5's `_his_open_evaluations()`.
- `slot.action_no_show()` (`group_hr_talent` or an interviewer): `no_show`, the meeting is archived, the applicant goes back to `kept`, and the link is sent again.
- Routes `auth="public"`, CSRF on, `sitemap=False`:
  - `GET /his/hr/candidate/<token>` renders by state. `kept` shows the free future slots of the job and the application form (ruling 12). `offer` shows the offer (Task 6). `refused` or `declined` with consent undecided shows the pool consent question. Anything else shows "nothing to do here".
  - `POST /his/hr/candidate/<token>/book` (`slot_id`, form fields).
  - `POST /his/hr/candidate/<token>/offer` (`answer=accept|decline`, `reason`).
  - `POST /his/hr/candidate/<token>/pool` (`answer=yes|no`).
  - An unknown token gets 404. An expired token gets the "link not valid" page. The page shows only the first name and the job title.
- Daily `_cron_interview_reminders(now=None)`: for each `booked` slot starting within the next 24 h with `reminded` False, one mail to the candidate and the interviewers, then `reminded=True`.

- [ ] **Step 1: Write the failing tests** in `test_slots.py` (`HttpCase` for the routes):
  - `test_booking_page_lists_free_future_slots_of_job` (a past slot, a booked slot and another job's slot are hidden)
  - `test_book_creates_meeting_and_moves_state` (event attendees, applicant `interview`, confirmation mail, form fields stored)
  - `test_slot_taken_twice` (Review Focus 2: book slot A for applicant 1 directly, then POST A for applicant 2. The page shows the "taken" message, applicant 2 stays `kept`, and the HTTP status is 200)
  - `test_no_show_reopens_booking`
  - `test_reminder_once_day_before`
  - `test_unknown_and_expired_token`
  - `test_page_shows_first_name_only`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** The page reuses the layout and CSS variables of `his_hr_lifecycle.hiring_upload_page`, and must work at phone width.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[IMP] his_hr_recruitment : creneaux d'entretien reserves par lien personnel, rappel la veille`.

---

### Task 5: Shared evaluation and verdicts

**Files:**
- Create: `his_hr_recruitment/data/survey_staff_interview.xml` (`noupdate="1"`), `tests/test_evaluation.py`
- Modify: `models/hr_applicant.py`, `data/recruitment_mail_templates.xml` (`mail_template_evaluation_reminder`), `data/his_hr_recruitment_cron.xml`, `security/his_hr_recruitment_security.xml` (`group_hr_talent` implies `hr_recruitment.group_hr_recruitment_user`; `group_hr_team_manager` implies `hr_recruitment.group_hr_recruitment_interviewer`; `group_hr_head` implies `hr_recruitment.group_hr_recruitment_manager`), `views/hr_applicant_views.xml`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `applicant._his_evaluators() -> res.users`: `_his_recruiter()` plus the requester (`job_id.his_requester_id`), without duplicates.
- `applicant._his_open_evaluations()`: once per evaluator, `survey._create_answer(user=u, check_attempts=False)` with `applicant_id`, where survey = `job_id.survey_id` or `survey_staff_interview`. A task "Evaluate the interview of <name>" goes to each evaluator, due at the slot date, with the link in the note.
- `his_talent_verdict`, `his_manager_verdict` (Selection `approve|refuse`), `his_eval_reminded_on`.
- `action_his_verdict(verdict)`: the caller must be one of the evaluators and their own survey answer must be `done` (`UserError` otherwise). Verdicts are recorded by role. Two approvals move to `salary` and give the requester a task "Enter the schedule and working days of <name>". One refusal calls `_his_refuse(the "Not a fit" reason, created in data)`.
- Daily `_cron_evaluation_reminders(today=None)`: for `interview` and `evaluation` applicants whose slot ended before today, one mail a day (`his_eval_reminded_on != today`) to each evaluator whose answer is not done. Once the slot has ended, the state moves to `evaluation`.
- Survey placeholder questions: skills fit (1-5), motivation (1-5), communication (1-5), comments. `access_mode` "token", no `restrict_user_ids`.

- [ ] **Step 1: Write the failing tests** in `test_evaluation.py`:
  - `test_booking_opens_two_evaluations` (two `survey.user_input` with `applicant_id`, two tasks)
  - `test_verdict_needs_own_survey_done`
  - `test_two_approvals_move_to_salary`
  - `test_one_refusal_refuses_and_notifies`
  - `test_daily_reminder_only_to_late_evaluator` (day after: one mail to the one not done; same day rerun: none)
  - `test_job_survey_wins_over_default`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[IMP] his_hr_recruitment : grille d'evaluation partagee, avis du recruteur et du manager`.

---

### Task 6: Salary against the grid, person match, offer, acceptance into hiring, retention

**Files:**
- Create: `his_hr_recruitment/models/his_hr_hiring.py` (`_inherit`), `report/offer_report.xml`, `tests/test_offer.py`
- Modify: `models/hr_applicant.py`, `controllers/candidate.py`, `views/candidate_templates.xml`, `data/recruitment_mail_templates.xml` (`mail_template_offer`, `mail_template_offer_reminder`), `data/his_hr_recruitment_cron.xml`, `security/*` (ACL read/write on `hr.applicant` for `group_hr_director`, with a rule `his_state = 'exception'` or `his_salary_decided_by_id = user.id`), `views/hr_applicant_views.xml`, `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- Terms on `hr.applicant`:
  - `his_salary` (Monetary, `groups="his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_admin,his_hr_dossier.group_hr_payroll,his_hr_dossier.group_hr_director"`), `his_salary_in_grid` (computed with the same groups).
  - `his_contract_type_id`, `his_start_date`, `his_contract_end_date`, `his_trial_end_date`, `his_calendar_id` (resource.calendar: schedule and working days, entered by the requester).
  - `his_salary_decided_by_id`, `his_staff_person_id`, `his_staff_suggested_person_id` (both `his.person`, readonly, `groups="hr.group_hr_user"`), `his_confirmed_new` (Boolean), `his_offer_sent_on`, `his_offer_reminded`, `his_offer_expired_listed`, `his_hiring_id`, `his_hiring_error` (Text), `his_retention_listed`.
- Methods:
  - `action_his_submit_salary()` (`group_hr_talent`, on `salary`): needs the salary, contract type, start date and calendar. In the grid it goes to `validation` (task for the head), otherwise to `exception` (task for `_his_hr_user("director")`).
  - `action_his_validate()`: `group_hr_head` on `validation`, `group_hr_director` on `exception`. It records `his_salary_decided_by_id`, then:
    1. `(person, suggested) = his.hr.hiring._his_match_person(partner_name, email_from, partner_phone, his_confirmed_new)`. A suggestion is stored in `his_staff_suggested_person_id`, with the same sticky notification as the hiring, and the state does not move. "Use Suggested Person" copies it into `his_staff_person_id`.
    2. When the person has an active `hr.employee`, the state is `mobility` with a task for `_his_hr_user("admin")` (ruling 11). Otherwise it is `validated`.
  - `action_his_send_offer()` (`group_hr_talent` or `group_hr_admin`, on `validated`): renders `report_offer_letter` (job, start date, contract type, salary, schedule, placeholder wording), attaches the PDF, sends `_his_send_link("mail_template_offer")`, `his_state=offer`, `his_offer_sent_on=today`.
  - `applicant._his_answer_offer(answer, reason, ip) -> bool` (sudo, from the page): returns False unless the state is `offer` and the link is valid.
    - `decline` leads to `declined`, core refuse with the reason "Declined the offer", and `_his_next_candidate_check()`.
    - `accept` leads to `accepted` and `date_closed=now`, then inside a savepoint `his.hr.hiring._his_create_from_vals(self._his_hiring_vals())`. The vals carry `person_id` and `applicant_id`, and the manager is the requester's employee. On an exception: `his_hiring_error` and a task for `_his_hr_user("admin")`; the page still thanks the candidate.
    - On success, the requester and `_his_hr_user("training")` get a task "<name> arrives on <date>" (Rec. 21, Onb. 2).
  - Both answers are logged in the chatter with the IP.
  - `_his_answer_pool(answer)` sets `his_pool_consent`.
- `his.hr.hiring` (`_inherit`) gains `applicant_id`. Its `_his_setup` override calls `super()`, then sets `applicant_id.employee_id`.
- Daily `_cron_offers_and_retention(today=None)`: the offer reminder (ruling 18, once), the expired-offer task (once), then CV retention (ruling 19, one task per applicant, flag `his_retention_listed`). The same job deletes `his.hr.api.request` rows older than 30 days (Task 7).

- [ ] **Step 1: Write the failing tests** in `test_offer.py`:
  - `test_salary_in_grid_goes_to_head`
  - `test_salary_outside_or_no_grid_goes_to_director`
  - `test_director_reads_only_exceptions` (the director cannot read an applicant in `validation`)
  - `test_validation_matches_existing_person` (same email as an existing `his.person`: suggestion, the state stays; after "Use Suggested Person" and a second validation: `validated` with that person)
  - `test_validation_creates_candidate_person` (a new `his.person` of type `candidat` with no matricule)
  - `test_internal_employee_goes_to_mobility` (Review Focus 5: no offer is possible, admin task)
  - `test_offer_accept_starts_hiring` (a hiring in `collecting` with the same `person_id`, terms copied, `applicant_id` set, upload mail sent, arrival tasks for the requester and training)
  - `test_offer_decline_refuses_and_loops`
  - `test_acceptance_hiring_failure_kept` (Review Focus 3: create an active employee for the person before accepting)
  - `test_offer_reminder_and_expiry_once`
  - `test_retention_listing` (refused 7 months ago without consent: listed once; with consent: not listed)
  - `test_signature_links_applicant_employee` (sign the hiring: `applicant.employee_id` set)
  - `test_offer_page_accept_http` (`HttpCase`: POST accept returns 200 with the thank-you text).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS, and all PR 2 hiring tests still pass.
- [ ] **Step 5: Commit** `[IMP] his_hr_recruitment : salaire et grille, rapprochement du referentiel, offre en ligne, passage a l'embauche`.

---

### Task 7: Public endpoint `/his/hr/api/v1/`

**Files:**
- Create: `his_hr_recruitment/controllers/api_v1.py`, `models/his_hr_api_request.py`, `tests/test_api.py`
- Modify: `controllers/__init__.py`, `security/ir.model.access.csv` (`his.hr.api.request`: read for `group_hr_talent`, nothing else; writes are sudo), `__manifest__.py`, `i18n/fr.po`

**Interfaces:**
- `his.hr.api.request`: `ip`, `email`, `outcome` (Char code), `applicant_id`. `create_date` is the counter's clock.
- `GET /his/hr/api/v1/jobs` (`type="http"`, `auth="public"`, `cors="*"`, `csrf=False`, `save_session=False`, methods GET and OPTIONS) returns `200 {"success": true, "jobs": [{"id", "title", "department", "description", "location", "contract_type", "closing_date", "questions": [{"name", "label", "type", "options"}]}]}`. The jobs come from `hr.job._his_open_domain()`. `description` is the job's HTML. `options` is set only for selections.
- `POST /his/hr/api/v1/applications` (`max_content_length=8 * 1024 * 1024`). The JSON body:
  `{"job_id": int, "name": str, "email": str, "phone": str, "cv": {"filename": str, "content_base64": str}, "answers": {<question name>: value}, "pool_consent": bool, "source": str}`.
- Order of checks, each with its status and a generic `{"success": false, "error_code", "error"}`:
  - origin not allowed: 403;
  - body not a JSON object: 400;
  - rate limited: 429;
  - job not open: 404;
  - validation: 422 (codes `missing_field`, `invalid_email`, `invalid_answer`, `consent_required` when the key is absent or not a bool, `invalid_cv`);
  - CV over `his_hr.api_max_cv_mb`: 413;
  - duplicate: 201 `{"success": true, "duplicate": true}`;
  - created: 201 `{"success": true, "reference": "<applicant id>"}`;
  - unexpected exception: logged, 500 "We could not record your application. Please try again."
- Every call that passes the origin and JSON checks writes one `his.hr.api.request` row before validating, excluded from its own count, as in Campus+.
- `_client_ip()` and `_client_ip_is_the_proxy()` are copied in behaviour from Campus+ (remote_addr only; stand down the per-IP limit with a warning when `proxy_mode` is on and `X-Forwarded-For` arrives without `X-Forwarded-Host`).
- Origins: `his_hr.api_allowed_origins`, comma list. Empty or `*` allows every origin (the README says to lock it down), and the allowed origin is echoed with `Vary: Origin`.
- Creation in sudo: `hr.applicant` with `partner_name`, `email_from`, `partner_phone`, `job_id`, `applicant_properties` (the answers coerced to the property types), `his_pool_consent`, `his_source`, and the CV as an `ir.attachment` on the applicant. Never `his.person`, never `partner_id` (ruling 8). Task 3's `create` takes over from there.

- [ ] **Step 1: Write the failing tests** in `test_api.py` (`HttpCase`, `url_open` with `data=json.dumps(...)` and headers):
  - `test_jobs_lists_only_open_staff_jobs` (an unpublished job, a closed job, a non-staff job and the Campus+ job are absent; the questions come from the properties definition)
  - `test_apply_creates_staff_applicant_only` (201; one applicant in `review`; the CV attached; no new `his.person`; `partner_id` empty)
  - `test_disallowed_origin` (403), `test_not_json` (400), `test_missing_answer` (422), `test_consent_absent` (422), `test_cv_disguised_exe` (422), `test_cv_too_large` (413, cap 1 MB), `test_rate_limit_per_email` (4th call: 429), `test_closed_job` (404), `test_duplicate_returns_201_without_creating` (Review Focus 4: none of the rejected calls creates an applicant)
  - `test_proxy_without_forwarded_host_stands_down_ip_limit` (patch `config["proxy_mode"]`; 21 calls from distinct emails: none 429).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `[IMP] his_hr_recruitment : point d'entree public versionne pour le site (postes, candidatures)`.

---

### Task 8: Translations, README, full CI replay, click-through, final review, PR

**Files:**
- Modify: the four `i18n/fr.po` files (`his_hr_dossier`, `his_hr_lifecycle`, `his_hr_recruitment`, `his_role_catalogue`), `his_hr_recruitment/README.md` (the flow, settings, role set-up, and the endpoint with `curl` request and response examples for both routes and each error code)

- [ ] **Step 1: Export** each module's terms from the run database (`--entrypoint odoo`, `-o /mnt/ws/x.pot`, a conf in the worktree root, a database with `calendar` installed). Every `msgid` has a French `msgstr`, including the `_inherit` model names. `git diff` of each `fr.po` shows no lost `msgid`.
- [ ] **Step 2: Lint**: `ruff check .`, `ruff format --check .` (this formats the plan's Python blocks too), `pylint --rcfile=.pylintrc` on `MODULES`, `python tools/verifier_polices.py`.
- [ ] **Step 3: Replay the CI test job** on a fresh database (`ci_replay.sh`, detached `docker run -d` + `timeout 590 docker wait`, rerun the wait until it exits), with `his_hr_recruitment` in `MODULES`. Expected: `0 failed, 0 error(s)` and no test-count drop on other modules versus PR 2's 1338.
- [ ] **Step 4: Click through locally** (seeded test server on the worktree) as Team Manager, Talent Acquisition, HR Manager, Executive Director (HR) and HR Administration:
  - a request outside the plan, through the director's decision;
  - publishing the job;
  - a `curl` application;
  - keeping the CV;
  - booking a slot on the candidate page at phone width;
  - both evaluations;
  - a salary outside the grid, through the director;
  - the offer accepted on the page;
  - the hiring created.

  Screenshot each step with the headless Chrome script and look at every screenshot. Then send real HTTP requests to the endpoint: each error code of Review Focus 4, with the status and body printed.
- [ ] **Step 5: Final review.** One fresh reviewer for the whole branch (superpowers:requesting-code-review), focused on access (director, manager, talent), the public routes and the endpoint. Fix every Critical and Important finding with a test that fails first. List the minor ones in the PR body.
- [ ] **Step 6: Commit** `[I18N] his_hr_recruitment, his_hr_lifecycle, his_hr_dossier : traductions francaises (recrutement)`. Push, then open the PR against `main` with the rulings, the minors taken, the deferred minors, and the staging steps:
  - `odoo-upgrade his_hr_recruitment --install`;
  - put `role_hr_director` on the director position;
  - set the director holder;
  - open the request window;
  - add one plan line and one grid line.
