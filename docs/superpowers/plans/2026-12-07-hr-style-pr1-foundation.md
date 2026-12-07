# HR style PR 1 (foundation + steps 1-2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the "HIS HR" visual language and re-skin My Space, To Do, leave request, leave approval, employee kanban and employee file with it.

**Architecture:** One shared SCSS file plus a vector wallpaper in `his_hr_base`, scoped by the `o_his_hr` class that HR view archs opt into; page-level rules use `.o_view_controller:has(.o_his_hr)`. View archs are regrouped into cards and a hero band with existing widgets only. No JS, no core patch, no his_theme change.

**Tech Stack:** Odoo 19 views (form/kanban), SCSS in `web.assets_backend`, SVG.

**Spec:** `docs/superpowers/specs/2026-12-07-hr-redesign-step3-style-design.md`

## Global Constraints

- Tokens from his_theme root only: `--his-navy-700`, `--his-navy-900`, `--his-teal`, `--his-ink`, `--his-ink-60`, `--his-line`, `--his-font-sans`.
- Ground `#f3f6fa`; card radius 14 px, border `#e3e9f1`; avatar 72 px with white ring; figures 2.25rem.
- Logical properties only; no uppercase, no letter-spacing (Arabic).
- English source strings + `i18n/fr.po` + `i18n/ar.po` for every new term.
- Render check at 1440x900 and 390x844, French (karim/meriem) and Arabic (walid), before the PR.
- Commits: author Endeavor, no Co-Authored-By; PR body in English.

## Review Focus

- A user without an employee file opens My Space: the hero must not show an empty avatar/name band with broken layout.
- Long names and long leave-type names on phone: cards must wrap, not overflow horizontally.
- Arabic: the hero, chips and progress bar mirror correctly; the wallpaper is not mirrored into nonsense.
- Non-HR screens (Sales, POS, Inventory) must render unchanged: every rule is under `.o_his_hr` or `:has(.o_his_hr)`.
- Approval card for a sick leave (no buttons, "For information") keeps its layout as well as a card with Approve/Refuse.

---

### Task 1: Foundation stylesheet and wallpaper

**Files:**
- Create: `his_hr_base/static/src/hr_style.scss`, `his_hr_base/static/src/img/hr_wallpaper.svg`
- Delete: `his_hr_base/static/src/registre.scss` (its rules move into `hr_style.scss`, renamed to the `o_his_hr*` scheme)
- Modify: `his_hr_base/__manifest__.py` (assets), `his_hr_space/static/src/his_space.scss` (keep only My Space specifics)

**Interfaces — Produces (class names later tasks and PRs use):**
- Scope: `o_his_hr` (arch class). Page: ground + band via `.o_view_controller:has(.o_his_hr)`.
- Blocks: `o_his_hero` (band content: `o_his_hero_avatar`, `o_his_hero_name`, `o_his_hero_meta`, `o_his_chip`), `o_his_card` (+ `o_his_card_title`, `o_his_card_sub`), `o_his_figure` (+ `o_his_figure_label`), `o_his_grid` (responsive card grid, 1/2/3 columns), `o_his_tile` (shortcut tile), `o_his_muted`, `o_his_next` (what happens next).
- State chips: `o_his_state` on a `badge` widget + decoration classes (info=blue, warning=amber, success=green, danger=red, muted=grey).
- Restyled when under `o_his_hr`: `.o_notebook` tabs, `.btn-primary/.btn-secondary`, `.o_field_progressbar`, `.o_kanban_record`, `.o_list_table`, `.o_view_nocontent`.

- [ ] Step 1: Draw `hr_wallpaper.svg` (1600x400 viewBox, transparent, 10-14 thin teal contour paths, stroke-opacity 0.18-0.35).
- [ ] Step 2: Write `hr_style.scss` with the blocks above; move Registre rules (uppercase fix on separators, `.o_hr_leave_title` hidden, subtitle inline, version label, leave row) under the new names.
- [ ] Step 3: Swap the asset in `his_hr_base/__manifest__.py`; rename the class uses in `his_hr_leave/views/hr_leave_views.xml` and `his_hr_dossier/views/hr_employee_views.xml`.
- [ ] Step 4: `./ui.sh up "his_hr_base,his_hr_leave,his_hr_dossier,his_hr_space"`; screenshot a non-HR screen (Sales list) before/after: identical.
- [ ] Step 5: Commit `[IMP] his_hr_base : style RH partage (fond, bandeau, cartes, puces d'etat)`.

### Task 2: My Space as a dashboard

**Files:** Modify `his_hr_space/views/his_hr_space_views.xml`, `his_hr_space/models/his_hr_space.py` (add `employee_image` related/computed `Image` field and `department_name`, `manager_name` Char for chips if not already present), `his_hr_space/static/src/his_space.scss`.

- [ ] Step 1: Hero on the band: avatar (`employee_image`, widget `image`), name, job line, chips. Hidden pieces when `not has_employee`.
- [ ] Step 2: Grid of cards: Leave (figure + progressbar of taken/allocated + pending chip + Request Leave primary), To Do (activity cards with kind chip and deadline), My requests (state chips), My procedures (4 tiles with icons).
- [ ] Step 3: Existing tests `his_hr_space` pass (`./t.sh "" "/his_hr_space" "his_hr_space"`): 0 failed.
- [ ] Step 4: Render walid (ar) and karim (fr) at both sizes; read the images.
- [ ] Step 5: Commit `[IMP] his_hr_space : Mon espace en tableau de bord (bandeau, cartes, tuiles)`.

### Task 3: To Do list, leave request, leave approval

**Files:** `his_hr_space/views/mail_activity_views.xml`, `his_hr_leave/views/hr_leave_views.xml`, `his_hr_base/static/src/hr_style.scss`.

- [ ] Step 1: To Do: `o_his_hr` on the kanban, cards with kind chip, deadline chip (red when late), empty state.
- [ ] Step 2: Leave form: context block becomes a card (type + state chip, balance figure with progressbar, "next step" line), dates and duration in a second card, one primary button.
- [ ] Step 3: Approval kanban: card with avatar, name, type chip, date block, balance after, Approve primary / Refuse secondary; sick leave shows an info chip "For information · HR decides".
- [ ] Step 4: `./t.sh "" "/his_hr_leave,/his_hr_space" "his_hr_leave,his_hr_space"`: 0 failed. Render walid new leave, karim approvals, both sizes.
- [ ] Step 5: Commit `[IMP] his_hr_leave : demande et approbation de conge au nouveau style`.

### Task 4: Employee kanban and employee file

**Files:** `his_hr_dossier/views/hr_employee_views.xml`, `his_hr_base/static/src/hr_style.scss`.

- [ ] Step 1: Employee kanban: `o_his_hr` class, people cards (round avatar, name, job, department chip).
- [ ] Step 2: Employee form: profile hero on the band (avatar, name, subtitle line, header buttons as a light toolbar), notebook tabs restyled, sheet as a card over the band.
- [ ] Step 3: `./t.sh "" "/his_hr_dossier,/his_hr_base" "his_hr_dossier,his_hr_base"`: 0 failed. Render meriem (fr) employee list + Walid's file, both sizes.
- [ ] Step 4: Commit `[IMP] his_hr_dossier : fiche salarie avec bandeau de profil, liste en cartes`.

### Task 5: Translations, CI replay, review, PR

- [ ] Step 1: `./i18n.sh <mod>` for each changed module; add fr/ar terms with `.superpowers/build_po.py` / `append_po.py`; `refs.py --fix`; `missing.py` reports 0.
- [ ] Step 2: ruff + lint as CI; `./ci_replay.sh` detached: 0 failed.
- [ ] Step 3: One fresh reviewer (opus) on the whole branch; fix findings.
- [ ] Step 4: Push, PR to main, merge on green, `odoo-upgrade` on staging, render smoke on staging.
