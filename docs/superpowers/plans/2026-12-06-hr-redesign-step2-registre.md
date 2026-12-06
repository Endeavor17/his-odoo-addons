# Plan: HR redesign step 2 (Registre, HR Files in six entries)

Spec: `docs/superpowers/specs/2026-12-06-hr-redesign-step2-registre-design.md`. Executed
natively in one branch (`feature/hr-registre`), one reviewer at the end.

1. **Menus** — folders Employees / Time / Talents in `his_hr_dossier/views/menus.xml`;
   re-parent the leaves of dossier, lifecycle, leave, time, qvp, mobility; Training and
   Mobility folders lose their groups (`group_ids` cleared by a `<record>`: a `menuitem`
   only adds groups on update); remove `menu_his_hr_leave`, `menu_his_training_my_needs`,
   `menu_his_my_mobility`. Test `his_hr_space/tests/test_menus.py`, update
   `his_hr_mobility/tests/test_ui_access.py`.
2. **Registre stylesheet** — `his_hr_base/static/src/registre.scss`; fix the two undefined
   tokens in `his_hr_space/static/src/his_space.scss`.
3. **Leave form** — `hr.leave` computes (`his_balance_after`, `his_duration_label`,
   `his_next_step`) and stored `his_refuse_reason`; `his_hr_leave/views/hr_leave_views.xml`.
4. **Approval kanban** — primary kanban view; the core action link
   `hr_holidays.action_view_kanban_manager_approve` re-pointed to it (one link per mode).
5. **Employee file** — `his_hr_dossier/views/hr_employee_views.xml` (class, subtitle, tab
   names and order, version label); CNAS Reduction to a bound server action in lifecycle.
6. **Translations** — export pots, merge fr/ar with `.superpowers/merge_po.py` and
   `.superpowers/t2.py`.
7. **Verify** — targeted tests, full local CI replay, render desktop + phone (Walid fr/ar,
   Karim, Meriem, menus per role), one reviewer, PR, merge on green, staging `-u`, smoke.
