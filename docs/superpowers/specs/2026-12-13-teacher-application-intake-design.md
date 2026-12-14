# Teacher applications: from the Google Form to Odoo

Short design, approved by the user 2026-12-13. Builds on
`2026-12-11-hr-academic-design.md` (process 01, Online Jobs, decision 6 of 2026-12-11).

## Why

Teachers apply through the Google Form "HIS CAREER | Application Form", linked from
his.edu.dz/en/our-teachers. At the end, the form asks them to email their CV to
career@his.edu.dz. That mail is forwarded to personal mailboxes and then dumped on HR.
HR sorts each application by hand against the open needs and calls people back.
The Odoo Online Jobs page (`his_hr_academic_jobs`, on staging since 2026-12-13)
already replaces the form: one submission takes the answers and the CV. It lacks two
of the four things HR sorts on, and it still needs the go-live steps below.

HR sorts on **rank, highest degree, modules and weekly hours** (user, 2026-12-13).
Rank and modules are on the Odoo form already. Degree and hours are not.

## Goals

- The academic application form (personal link and `/jobs`, one shared template)
  asks for the highest degree and the weekly hours. Rank becomes required.
- HR can see, filter and group the CV pool on rank, degree and hours, including the
  pool of a need (`action_open_pool`).
- A mail sent to an academic call's alias becomes an applicant and gets the form
  link. This is in the 2026-12-11 design but has no test yet. Prove it with one.
- Go-live steps written down (catalogue, test modules, published call, alias, website
  link, Google Form), each with the person who has to do it.

## Non-goals

- The "Online Education" page of the Google Form. HR can ask for it later. Each
  extra question is a field, a form line, translations and, if wanted, an import column.
- Home university, years of teaching, wilaya and travel. Not asked for now.
- Matching a mailed CV to an existing applicant with the same email. Duplicates are
  merged when the mailed applicant fills the form through the personal link
  (`_his_acad_merge_duplicates`). An applicant who never fills it stays as a
  `form_sent` duplicate, visible to HR.
- Prod. Changing the website link, closing the Google Form and forwarding career@
  wait for the prod Odoo.

## Anti-goals

- A module list kept anywhere but the catalogue. The form reads the live catalogue,
  so a Registrar rename or a new module reaches the page with the next catalogue
  import.
- Rejecting old pool records for missing answers. Degree and hours are required on
  the web form only, never as a database constraint. The 541 imported pool records
  stay valid with the two fields empty.

## Facts found (2026-12-13)

- The CV pool sheet (FACULTY AFFAIRS 26-27, tab "DATA BASE CVs") has 2,767 rows:
  2,245 legacy rows ("DATABASE 2019-2026") and 522 "Form" rows (2026-05-22 to
  2026-11-07). Those "Form" rows come from a newer Google Form (Campus+, flipped
  learning, time slots). It is not the "HIS CAREER" form that the website links to.
  The sheet has **no degree column and no weekly hours column**, so the existing pool
  cannot be backfilled. Where the "HIS CAREER" answers land is unknown: no tab of that
  spreadsheet matches it.
- The staging catalogue holds 154 modules, all from the Spring 2027 tab (S2, S4, S6
  and Master semester 2). The Fall semester (id 1) has no Catalogue Tab set, so its
  modules (Analyse 1, Programmation Orientée Objet, Compilation…) are missing.
  Ten test modules, TST101 to TST110 ("Module fictif"), are active.
- The catalogue import never archives a module that disappears from the Registrar's
  sheet. Someone has to archive it by hand.
- The only academic call on staging is "Teachers – CV pool": unpublished, with no
  alias. `/jobs` shows no teaching call today.
- Faculty Affairs may create calls, but may not publish them or set their alias
  (`FA_CALL_FIELDS`). An administrator or website publisher does that.

## Approaches

1. **Extend the shared academic form (chosen).** Add two selection fields to
   `hr.applicant` in `his_hr_academic`, add them to the shared form template, the
   checks, the applicant views and the translations. Both the personal link and
   `/jobs` get them at once.
2. Keep the Google Form and import its answers through n8n. Rejected: it goes back
   on the 2026-12-11 decision, and the CV still arrives by mail on its own.
3. Free-text questions in the "Other wishes" box. Rejected: HR can't filter on it.

## Design

- `his_acad_degree` (Selection, "Highest Degree"): `hdr` University Habilitation (HDR),
  `state_doctorate` State Doctorate, `doctorate` Doctorate (PhD), `magister`
  Magister, `engineer` State Engineer, `master` Master, `des` DES, `deua` DEUA,
  `licence` Licence (Bachelor), `other` Other. Same list as the Google Form.
- `his_acad_weekly_hours` (Selection, "Weekly Hours Available"): `3` to `12`, plus
  `no_limit` No Limit. *Builder's call:* a selection, not an integer, so HR can
  group by it and "no limit" needs no magic number. Upgrade to an integer if HR
  wants "at least N hours".
- Form: both fields go in "Your profile", next to the rank, and all three are
  required (`required` in HTML plus server-side errors `grade`, `degree`, `hours`).
  *Builder's call:* rank becomes required because HR sorts on it.
- `_his_acad_submit_form` writes both. `_form_values` reads them back and passes the
  two option lists. `_values_from_post` reads `degree` and `hours`.
- Applicant views (academic list, search, form): show degree and hours. The search
  view gets group-by Rank, Degree and Weekly Hours. The need's pool action uses the
  same list and search, so HR sorts a need's pool with them.
- W6 (CV pool import): unchanged, because the sheet has no such columns.
- Mail alias: a test sends a mail with a PDF attached to the alias of an academic
  call. It expects an applicant in `form_sent`, the form-link mail sent and the CV
  attached. Code changes only if the test fails.
- Translations: French and Arabic for every new term (`i18n/fr.po`, `i18n/ar.po`).
  After rebuilding the `.po` files, diff them against main for dropped msgids.
- `docs/HANDOFF.md`: the go-live list below.

## Go-live steps (not code)

| Step | Where | Who |
|---|---|---|
| Load the Fall modules (S1, S3, S5…) into the catalogue: the Fall 2026 tab has no module code, so W2 cannot read it; they come with the go-live load (`docs/HANDOFF.md`), or Faculty Affairs add codes to that tab | staging, then prod | Faculty Affairs, then us |
| Archive TST101 to TST110 | staging | us (test data) |
| Create a teaching call ("Teach at HIS"), publish it, set its alias to `career` (prod only; staging uses another alias, so one mailbox never feeds two servers) | staging, then prod | Faculty Affairs creates it; an admin publishes it and sets the alias |
| Forward career@his.edu.dz to the Odoo mailbox, keeping the `To` header | prod | mail administrator |
| Replace the Google Form link on his.edu.dz/en/our-teachers with the `/jobs` call | prod | website owner |
| Close the Google Form with a message pointing to the new page | prod | form owner |
| Archive a module the Registrar drops | each semester | Faculty Affairs |

## Answered

- The Fall 2026 tab carries no module code (found in `docs/HANDOFF.md` while building,
  2026-12-14), so a W2 run cannot load the Fall modules; until the go-live load, the form
  offers only the Spring modules plus "Other modules or subjects".

- career@ receives teacher CVs only, no staff CVs (user, 2026-12-13): forwarding it whole
  to the teaching call's alias is safe.

## Open questions (they don't block the build)

1. Where do the "HIS CAREER" answers land, and is that form or the newer one the
   current one?
