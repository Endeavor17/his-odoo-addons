# HR redesign, step 3: raise the style, then apply it everywhere

Date: 2026-12-07. Owner: Endeavor. Decided by Mohamed the same day.

## Intent

Steps 1 and 2 (My Space, To Do, leave request, leave approval, employee file)
"look basic": they are standard Odoo forms with better wording. Mohamed wants
the HR modules to have a proper, designed UI, comparable to dedicated HR
products, not a functional pass. Charts will come later from Metabase; this step
is about how the Odoo screens look.

His words: raise the style first, look at how competitors handle each part,
wallpapers, background pictures, effects and colours are welcome, keep it
professional. Staging data and surveys are test data only.

## Goals

- One HR visual language, shared by every HR screen, that reads as a product
  (HiBob, Personio, 360Learning, Typeform level) and not as a stock Odoo form.
- Re-skin steps 1-2 with it, then the 10 remaining audit journeys and the 7 HR
  survey pages.
- Desktop 1440x900 and phone 390x844, French and Arabic (RTL) all correct.

## Non-goals

- Emails and PDFs (later, PDFs on LibreOffice templates).
- Charts and analytics (Metabase, later).
- Functional changes, except where a functional defect shows on screen as
  clutter or nonsense (wrong label, raw Events tabs, misleading empty state).
- his_theme, the POS, non-HR apps, the Odoo home screen icons and user menu
  (brand points Mohamed raises with Abdo).

## Anti-goals

- Marketing-site kitsch: no emoji, no stock photos of smiling people, no neon,
  no motion that slows work down.
- Anything that breaks Arabic (letter-spacing, uppercase, physical left/right).
- Core Odoo JS patched for looks.

## Competitor findings that shape the design

- HiBob, Personio: the home is a branded page with a header in company colours,
  cards (leave balance with a Request button, my tasks, shortcuts) and people
  with photos everywhere.
- Personio, Employment Hero, NetSuite: an approval is a card with the person,
  dates, remaining balance and Approve / Decline on the card.
- HiBob, Dribbble HR concepts: the employee file opens on a profile header
  (cover band, photo, role, team), summary cards, then details.
- 360Learning: a training session has a wide 16:9 cover under a dark gradient
  with the title on it.
- Typeform and survey-design guidance: one question per screen, big tappable
  answers, a progress bar, the brand's own background; most answers come from
  phones.
- Good Odoo 19 backend themes restyle with CSS only (pill buttons, themed tabs,
  cards, chatter).

## Approaches

1. **CSS + view archs in the HR modules (chosen).** A shared stylesheet in
   `his_hr_base`, scoped by an `o_his_ui` class that HR views opt into. Views are
   reorganised into cards and headers; display-only blocks use existing widgets.
   No JS, no core patch, no his_theme change. Works with every Odoo upgrade that
   keeps the class names.
2. A backend theme module restyling the whole of Odoo. Rejected: touches non-HR
   apps and his_theme's ownership, and the audit is about HR.
3. OWL client actions (custom JS pages) for each HR screen. Rejected: much more
   code, loses Odoo's standard form behaviour (save, chatter, access), and the
   audit rules keep logic in views.

## The visual language ("HIS HR")

All values derive from his_theme root tokens (`--his-navy-700`, `--his-navy-900`,
`--his-teal`, `--his-ink`, `--his-ink-60`, `--his-line`, `--his-font-sans`).

- **Ground.** HR screens sit on a cool light ground (`#f3f6fa`). The top of the
  page carries a navy band (navy-900 to navy-700 gradient) with a vector
  wallpaper of thin teal contour lines at low opacity (`hr_wallpaper.svg`,
  drawn for HIS, no third-party asset). Content cards overlap the band.
- **Cards.** White, 14 px radius, 1 px `#e3e9f1` border, two-layer soft shadow.
  Card title: 1rem semibold ink, optional muted subtitle; sections inside a card
  are separated by space, not by grey lines.
- **Hero.** Identity screens (My Space, employee file, training session) open
  with the person or session on the band: 72 px avatar with a white ring, name
  in white 1.75rem, a role line in white 75 %, and chips (department, manager,
  seniority).
- **Figures.** Key numbers 2.25rem semibold navy with a label under them; a
  progress bar (Odoo `progressbar` widget, restyled thick and rounded, teal on a
  navy tint) where a ratio matters (leave balance).
- **Status chips.** Pills with a coloured dot: waiting = amber, approved = green,
  refused = red, draft = grey, information = blue. Same look on every model.
- **Buttons.** Primary: solid navy, 10 px radius, medium weight. Secondary:
  white with navy border. Destructive: red text. One primary per screen.
- **Tabs.** Notebook tabs as an underline bar: muted labels, active label navy
  with a 3 px teal underline; no boxed tabs.
- **Lists.** Taller rows, muted header without uppercase, hover tint, chips for
  states, avatars next to people.
- **Kanban cards.** Card style above, avatar left, title, meta line, chip,
  actions right; 12 px gap between cards.
- **Empty states.** A drawn line icon (CSS mask on an inline SVG) in teal on a
  tinted circle, one sentence that explains, no "create a document" when the
  user cannot create.
- **Phone.** The band shrinks, cards go edge to edge with 12 px gutters, actions
  become full-width buttons at the bottom of their card.
- **RTL.** Logical properties only (`margin-inline-start`, `inset-inline-end`),
  no letter-spacing, no uppercase; gradients that carry direction are mirrored
  with `/*rtl:ignore*/` only where intended.

Scoping: views add `o_his_ui` to their arch `class`. Forms put the class on the
controller root; kanban and list put it on the renderer, so page-level rules
target `.o_view_controller:has(.o_his_ui)`. Nothing outside HR changes.

## Delivery (one PR each, all to main, merged on green CI, staging upgraded and checked)

1. **Foundation + steps 1-2.** Stylesheet and wallpaper in `his_hr_base`; replaces
   `registre.scss` (kept selectors renamed). My Space as a dashboard (hero,
   balance card with bar and Request button, To Do cards, My requests with
   chips, procedures as tiles); To Do list; leave request form; manager
   approval cards; employee kanban (people cards) and employee file (profile
   hero, tabs restyled).
2. **Surveys.** The 7 HR surveys (QVP, training evaluation, contract evaluation,
   recruit follow-up, manager follow-up, staff interview, exit interview) on a
   HIS answering page: navy wallpaper, white centred card, HIS seal and name,
   teal progress, big answer buttons, no "Powered by Odoo", no A-E key hints,
   phone first. Scoped to these surveys only (other company surveys keep the
   Odoo look).
3. **Employee and manager journeys.** Attendance anomalies (mine and my team's),
   overtime request, training need and registration, mobility request and
   opinion, Rate My Team (one card per person on phone), job request.
4. **HR journeys.** Hiring checklist, pay sheet (grouped per employee, totals),
   training plan and session (HIS session form with cover band, HIS tabs
   first, no ticket/sales chrome), Talent view (cards with photo and colour
   dot), retention file.
5. **Director results.** A designed results page in Odoo: QVP traffic light with
   real colours and the 5-respondent minimum explained, turnover with the count
   of employees without a contract date, training figures. Charts stay for
   Metabase.

## Left to the builder

Exact spacing values, the wallpaper drawing, which existing fields feed each
card, and per-screen layout details, all checked by rendering both sizes in
French and Arabic before each PR.

## One design system, HR as the pilot (Mohamed's question, 2026-12-07)

ERP practice (SAP Fiori, Oracle Redwood, Microsoft Fluent, Workday Canvas) is one
visual language across all modules; modules differ by screen pattern, not by
look. This style is therefore built as the HIS design system with HR as its
pilot: generic class names (`o_his_ui`, `o_his_card`, `o_his_chip`...), values
from his_theme tokens. Once approved, the stylesheet moves to a shared base
(his_theme with Abdo, or a small `his_ui` module) and other modules opt in by
adding `o_his_ui` to their views.
