# his_mascot: onboarding mascot, guided tour, basic chatbot (design)

Date: 2026-12-18. Status: **plan approved and character validated by the user on 2026-12-18**. Nothing is coded.
Plan: `docs/superpowers/plans/2026-12-18-his-mascot.md`.
Character canvas (page "Zellij ring"; round 1 kept on a second page): https://claude.ai/artifact/JZFf4Sm7q4SidLSjyEbcXK

## 1. Intent

A new member of staff opens the ERP and does not know where anything is. A small character in the bottom corner
greets them once, offers a five-stop tour, opens the PDF guide without leaving the page, and answers small talk.
She is a welcome and a guide, not a work assistant: she has no access to business data, by construction.

Goals: one addon `his_mascot`, removable without trace; V1 without any LLM; V2 adds an optional LLM behind
settings. Non-goals: answering questions about HIS data, remembering conversations, running in the POS, website or
portal. Anti-goals: a slow provider freezing Odoo, a message or a key ending up in a log, a mascot covering a
button somebody needs.

## 2. What was found in the code (Step 0)

Read in the `odoo:19.0` image (build 20261203, Community, no Enterprise addons) and in this repository.

| Subject | Fact | Consequence |
|---|---|---|
| How it runs | Local: `docker-compose.yml`, image `odoo:19.0`, repo mounted on `/mnt/extra-addons`. Staging: GHCR image built from `Dockerfile`, addons in `/opt/his-addons`, new modules are **not** auto-installed (`odoo-upgrade his_mascot --install`). | Same as every other module. |
| Installed locally (`ci_offer`) | 168 modules; `web`, `mail`, `web_tour`, `hr`, `point_of_sale`, `website`, `web_responsive`, `his_web_ui`, `his_theme`, `his_hr_space` installed; `im_livechat` not. Active languages: `fr_FR`, `en_US` only. | Arabic (`ar_001`) must be activated on the test database to check RTL. |
| Always-mounted component | Registry `main_components` (`web/static/src/core/main_components_container.js`), entries `{Component, props}`, each wrapped in an error handler that removes a crashing entry. | The mascot is one entry. A crash removes her and leaves Odoo intact. |
| POS, website, portal | Each page only holds what its own bundle registered. `/pos/ui` loads `point_of_sale.assets_prod`, a hand-picked list **without** `web.assets_backend`. | Files shipped only in `web.assets_backend` never load in the POS, customer display, website or portal. "Disabled in POS" needs no code, only a guard test. |
| PDF.js | `web/static/lib/pdfjs/web/viewer.html`, version 4.8.69. Core builds `/web/static/lib/pdfjs/web/viewer.html?file=<encoded url>#pagemode=none` in an iframe (`file_model.js`, `pdf_viewer_field.js`) and hides buttons with `hidePDFJSButtons()` (`web/static/src/core/utils/pdfjs.js`). Core `FileViewer` is fullscreen only and `web_responsive` patches it. | Own small dialog: Odoo `Dialog` + the shipped viewer page in an iframe. This is how core embeds PDF.js; it is not an iframe on the raw PDF. |
| Dialog | `web/static/src/core/dialog/dialog.js`: `size`, `title`, `footer` slot; Esc closes through `useHotkey`; fullscreen when `env.isSmall`. | Free mobile behaviour. Esc typed while focus is inside the iframe does not reach the parent: must be forwarded. |
| web_tour | Models `web_tour.tour` / `web_tour.tour.step` exist, but a manual tour advances only when the user performs the step's action on the target; a step with no action is skipped; there is no Next button, no dimmed overlay, no per-step groups field. No spotlight library in core. | Odoo's tour system does not fit an explanatory tour. See 4.2. |
| App grid and menus | Toggle `.o_grid_apps_menu__button`; tile `a.o-app-menu-item[data-menu-xmlid="…"]` (the inner `.o_app` carries the same attribute: be specific). My Space = `his_hr_space.menu_his_space_root`; Discuss = `mail.menu_root_discuss`. Users land on the grid (`his_web_ui`). User menu `.o_user_menu` is hidden under `md`; the item is `[data-menu="preferences"]`, labelled "My Preferences" (no "My Profile" in v19). | Selectors for the five stops. On a phone the profile stop needs the burger menu or is skipped. |
| Bottom-right corner | Discuss chat bubbles are fixed at `right: 25px; bottom: 10px`, 56 px wide, `z-index` 20, and can be dragged. Their bottom is `calc(var(--mail-ChatHub-bubbles-bottom) + var(--mail-ChatHub-bubbles-bottomLift))`. Chat windows open to the left of that column; on a phone a chat window is fullscreen. Nothing in our own SCSS uses that corner. | The corner is already taken. See 4.1. |
| Per-user flag | `res.users.settings` (in `base` in v19), own-record rule, sent to the client at load, written with `user.setUserSettings(key, value)`. HANDOFF trap 3: a new field on `res.users` can blank the till. | The flags live on `res.users.settings`, not on `res.users`. |
| Settings | `config_parameter=` fields; secrets with `groups="base.group_system"` (`google_recaptcha`); `ir.config_parameter` readable by system only; replaceable file = related Binary on a persistent record. Parameters created this way have no XML id and **survive uninstall**. | An `uninstall_hook` deletes `his_mascot.%`. |
| RTL | The whole compiled bundle goes through `rtlcss`; inline styles do not. Repo rule: logical properties only. The chat bubbles' inline `right:` is not flipped. | Our stack moves to the left in Arabic; the bubbles may stay right. To check by rendering. |
| Translations and CI | English source + complete `i18n/fr.po` and `ar.po`, enforced by `his_access_base/tests/test_langue_interface.py` (French accents in a source string fail CI). New module must be appended to `MODULES` in `.github/workflows/ci.yml`. Browser tours do not run in CI. | The French sentences of the brief are `fr.po` translations of English sources. |
| Outbound HTTP | Core uses plain `requests` with a timeout. No generic rate-limit helper in core. | Own small counter table. |
| Workers | Staging: 4 workers per HANDOFF (the compose file is in `his-infra`, not read). `limit_time_real = 120`. | The concurrency cap must work across processes. |

## 3. Decisions taken from the brief, unchanged

Everything in Appendix A stands. The points below only add what the brief left open.

## 4. Approaches and choices

### 4.1 Where the two buttons sit

- A. Bottom-right, and Odoo's chat bubbles are lifted above them with Odoo's own CSS variable
  `--mail-ChatHub-bubbles-bottomLift`, only while the mascot is shown. **Chosen**: keeps the corner the brief asks
  for, one SCSS rule, gone on uninstall.
- B. Bottom-right, shifted left of the bubble column. Rejected: chat windows open exactly there.
- C. Bottom-left. Rejected: not what was asked, and it is where the Arabic layout puts it anyway.

Other rules: `z-index` 20 (same layer as the bubbles, so dialogs, dropdowns and the app grid's own popovers stay
above); hidden while the Discuss app is open and while a fullscreen chat window is open on a phone (CSS `:has()`,
no patch on `mail`); 48 px buttons under 768 px, 56 px above. If A does not survive rendering (dragged bubbles,
RTL), the implementer stops and reports instead of improvising.

### 4.2 Tour engine

- A. Odoo `web_tour`. Rejected on facts: no Next, no overlay, no groups, steps without an action are skipped.
- B. **driver.js 1.x vendored** in `his_mascot/static/lib/driverjs/` with a `VENDOR.md` (version, sha256, MIT
  licence), loaded lazily with `loadJS` / `loadCSS` only when a tour starts. **Chosen**: overlay, popover
  placement, keyboard, resize and scroll already solved and tested on phones; nothing added to the page weight of
  a normal load (staging has been measured at 16 KB/s).
- C. Own OWL spotlight (about 200 lines). Kept as fallback if driver.js misbehaves in RTL or inside the app grid.

Steps are records (`his.mascot.tour.step`): title, text, CSS selector, position, groups, "open the app grid
first". A step is dropped server-side when its groups do not match, and client-side when its target is absent or
invisible. Targets are plain selectors, not `ref()`, so the module depends on neither `mail` nor `his_hr_space`.

### 4.3 Concurrency cap for LLM calls (V2)

- A. **PostgreSQL transaction-level advisory locks**: `pg_try_advisory_xact_lock(KEY, slot)` for slot 1..N on the
  request's own cursor; no free slot means the fallback at once, never a wait. **Chosen**: works across workers
  and across servers sharing the database, needs no table and no cleanup, and a killed worker releases its slot
  because its connection closes.
- B. A lease table with expiry. Rejected: more code, needs a sweeper.
- C. Redis or a file lock. Rejected: new infrastructure, or wrong across containers.

With N = 2, timeout 8 s (connect 3 s) and 4 workers, the worst case is two workers busy for about 11 s while the
other two serve Odoo. The hourly and daily counters are reserved **before** the call in a separate short
transaction (atomic `INSERT … ON CONFLICT … DO UPDATE … WHERE count < limit`), so no row lock is held during the
call. The HTTP read is streamed against a monotonic deadline, because `requests`' read timeout is per socket
read, not total.

### 4.4 No path to business data (V2)

Enforced by shape, not by prompt:
- `tools/llm.py` imports nothing from Odoo (a test parses its imports) and exposes
  `build_payload(system_prompt, user_text, model, max_tokens)`: four scalars in, one dict out.
- The controller takes one argument, `text`. No context, no record id, no history.
- A test patches `requests.post` and asserts the JSON body equals the expected dict exactly, and that the test
  user's name, login and e-mail appear nowhere in the request.
- No `tools`, no `user` field, no conversation history: each message is sent alone.

## 5. Better options proposed (each is my call; say no to any of them)

1. **Flags on `res.users.settings`** (`his_mascot_onboarding_done`, `his_mascot_display`) instead of a field on
   `res.users`: readable and writable by the user with no access hack, and no risk for the till.
2. **"Open in browser" opens the PDF.js viewer page in a new tab**, not the raw PDF: on Android Chrome the raw
   PDF would be downloaded instead of shown.
3. **API key is write-only in Settings**: the form shows "a key is stored" and an empty field; the key is never
   sent back to the browser, even to an admin.
4. **Message length cap of 500 characters**, checked before anything else; longer goes to the fallback.
5. **Fixed sentinel line appended in code** to the editable system prompt, so an edited prompt cannot lose the
   "I cannot answer" signal.
6. **Counters by user and hour** (default 20 per hour per user, 500 per day in total, purged after 90 days).
7. **Guide button hidden while no PDF is uploaded**, and the tour's guide stop is then skipped.
8. **Hidden inside Discuss** rather than floating over the composer.
9. Not built, only noted: a guide per language (fr / ar); a circuit breaker that pauses the LLM after repeated
   failures; a filter refusing messages that look like e-mails or phone numbers.

## 6. Message pipeline

`reply(text)` on the server, in this order; the first that answers wins:

1. Empty or longer than 500 characters: fallback.
2. Profanity (`his.mascot.badword`): normalise (lower case, strip Latin accents, strip Arabic diacritics and
   tatweel, unify alef / ya / ta marbuta forms, collapse letter runs, split on non-alphanumerics so 3, 7, 9 stay
   inside words), then match **whole tokens or whole token sequences**, never substrings. Returns the two joke
   lines and a 3000 ms delay; the client shows line 1, typing dots, line 2. No log, no counter, no notification.
3. Scripted answers (`his.mascot.answer`, kind `scripted`): same normaliser without run collapsing, triggers one
   per line, phrase match on token boundaries, lowest sequence wins. May carry a link or a tour step.
4. LLM, only if enabled and fully configured (V2).
5. Fallback: the `fallback` record of `his.mascot.answer` (translatable, edited from Settings); if it is missing
   or empty, the constant in code.

Fallback source text, exactly: `Please excuse my ignorance, the Digital Transformation team is working on adding
more intelligence to me once capacity allows it.` Sentinel: `[[NO_ANSWER]]`.

## 7. Risks

1. **Data leaving the country.** `integrate.api.nvidia.com` is a foreign service. Whatever staff type goes there,
   despite the banner. The LLM ships disabled; turning it on for real users is a decision for the user (Algerian
   law 18-07), and a self-hosted endpoint only needs three settings changed.
2. **Corner collision** with chat bubbles, in LTR and RTL: design choice 4.1 A is inferred from source, not yet
   rendered.
3. **driver.js in RTL and inside the app grid** (a fixed panel): unverified until rendered.
4. **Seed word list**: I can write French; the Darija entries (Arabic script and Arabizi) need a native check.
   The list is admin-editable and seeded `noupdate`.
5. **Mascot animations inside `<img>` SVG** and `prefers-reduced-motion`: to check in Chrome and Firefox.
6. **Selectors move between Odoo builds.** A guard test (as in `his_discuss`) checks the selectors of the seeded
   steps still exist in the installed sources.

## 8. Open questions (defaults are applied unless the user says otherwise)

1. Fallback for French users: the English sentence as written, or a French translation? Default: French
   translation in `fr.po`, Arabic in `ar.po`, English source exact.
2. LLM model name for the NVIDIA endpoint. Default: left empty; the LLM stays off until base URL, key and model
   are all set.
3. Per-user limit: 20 per hour, total 500 per day, 2 calls at once. Fine?
4. The joke names "M. Bounoua, DSI" in a translation file. Keep there (default), or make both lines settings?
5. Which PDF is the guide? None is shipped.

## 8b. Character direction (given by the user on 2026-12-18, replaces the two rounds)

The user set the six meanings aside and gave the direction directly: an **ink ring, hollow in the middle**, whose
ink is coloured like the zellij of the Algerian national team's warm-up shirt, **pulsing**, with the **zellij
moving inside the stroke**. Only the ink is coloured; nothing fills the circle.

Corrections by the user on the canvas, same day: the heavy blot became a **splash**, small and tidy; and **the
splash travels along the ring while the ring itself never rotates**.

How it is made: the ring and the splash are two masks over the same drifting zellij tile; the splash layer turns
around the centre and its fill counter-turns, so the tiles stay upright. The five states are movement only: idle
breathes while the splash wanders; waving swings the splash at the top; pointing sends it to the side of the
target; thinking makes it lap the ring; shocked makes the ring jump and the splash burst. Five swappable files and
one stylesheet: `docs/superpowers/specs/2026-12-18-his-mascot-assets/`.

My calls, to confirm: the ring is generated from scratch, not traced from the reference image (the brief's own
rule); the tile is a traditional star and cross, not a copy of the shirt's print; navy and teal are HIS's exact
values; a bolder cut of the ring is used at button size; no face.

## 9. Gates

1. Plan approved by the user: server-side work may start (Tasks 1 to 4).
2. The user validates the zellij ring of section 8b (or asks for changes, made in a design session): only then
   may any client UI be built (Tasks 4 to 8).
3. End of V1: stop, show how to test, wait for the go.
4. End of V2: stop, show how to test.

## 10. V3 direction: Zellij helps with the ERP (decided by the user on 2026-12-18, not designed yet)

**Decision.** V2 is skipped: V3 turns Zellij into an ERP helper directly. The model call is **plain `requests` inside
Odoo**, sending the standard OpenAI-compatible `tools` field. No agent framework, no new Python package, no new
container. (The user first chose the OpenAI Agents SDK, then dropped it the same day for this reason: installed in the
Odoo image, version 0.28 adds 33 packages and replaces four that Odoo installed (urllib3, certifi, idna,
typing_extensions), against the image's rule that pip never replaces a library Odoo installed. It also uploads usage
traces to OpenAI by default. Running it as a separate service would have isolated it, at the cost of one more
container to operate. Kept for later, if Zellij ever needs real multi-step work.)

**Why plain `requests` is enough.** In this design the model only picks one helper per question, or writes a short
chat reply, so there is no multi-step loop to manage. The safety pieces planned for V2 carry over: the key is never
shown back once saved, an 8 s deadline, at most 2 calls at a time across workers, counters per user and per day, and a
test of the exact payload sent. Goose fits a later, separate use: staff running it on their own PC with an Odoo MCP
server, under their own rights.

**Rules the V3 design must keep** (proposed on 2026-12-18; to be settled in the V3 design session):
- The agent acts as the logged-in user, never `sudo`: Odoo's access rules and the `his_access_base` roles decide
  what it can reach.
- Tools come from a short allowlist of purpose-built helpers (for example: my leave balance, my open requests, the
  status of my purchase request, find a menu, open a record). There is no generic "search any model" tool, and
  each tool returns only the fields it needs.
- The model routes and does not read: it chooses a tool and its parameters, and our code shows the result to the
  user directly. ERP data never enters the model's payload, so none of it leaves the country, and text planted in a
  record cannot instruct the model.
- Some areas stay out of reach even when the user may read them (pay, medical leave, HR files, accounting, other
  people's messages). For these Zellij only gives a link.
- Read-only first. Later, at most a prepared form that the person checks and submits: Zellij never saves on its
  own.
- Logs record the tool, the user and the time, never content. Per tool, a test with a user without the right gets
  nothing, and a payload test proves no ERP data reaches the model.

## Appendix A: the brief, as given by the user on 2026-12-18

**Hard rules**
- No changes to Odoo core or Enterprise code. Inheritance and patches from our addon only.
- Uninstalling the addon must return Odoo to its previous state.
- Local or staging only. Never touch production.
- The production VPS is CPU only. No local model inference.
- No LangChain or any agent framework. Use `requests` against an OpenAI-compatible API.
- The chatbot must have no path to business data: no tools, no ORM results, no record context, no user name,
  email or role in the LLM payload. Enforce this in code, not in the system prompt.
- No secrets in code, Git, logs or the browser.
- UI in French by default, translatable, and RTL-safe for Arabic.

**Character.** Not decided; build no mascot UI until validated. Round 1: the meaning of the circle (a ring
inspired by the idea of the circular logograms of *Arrival*, original design, 5 to 6 options). Round 2: three
character options; the circle is the body and zellij is its skin, not a costume; the meaning stays readable.
States: idle, waving, pointing, thinking, shocked. Respect `prefers-reduced-motion`. Assets swappable (SVG/CSS,
one file per state or one parametrised SVG).

**UI.** Two round floating buttons stacked bottom-right: the mascot at the bottom (opens the chat panel), the
Guide button directly above (opens the PDF guide). Desktop and mobile/PWA. Must not cover Odoo action buttons,
the Discuss composer or POS screens. Disabled in POS. The user can minimise or hide her.

**Onboarding.** Per-user flag `onboarding_done`. She greets and offers the tour on first login. Skippable,
replayable from the panel. Spotlight tour: app menu, My Space, Discuss, profile, PDF guide. Steps are editable
records, filtered by user groups; silently skip a step whose target the user cannot see. The Guide button opens
the PDF in a modal on top of the current page, with Download, Open in browser (new tab) and Close (also Esc),
rendered with the PDF.js viewer Odoo ships. The PDF is replaceable by an admin from Settings and readable by all
internal users.

**Message pipeline, in this order.**
1. Profanity check: admin-editable list for French, Arabic, and Darija in Arabic script and Arabizi (3, 7, 9).
   Normalise first, avoid substring false positives. On a match never call the LLM. Show "C'est noté. Je fais un
   rapport à M. Bounoua, DSI, avec les RH en copie...", then typing dots for 3 seconds, then "...bon, pour cette
   fois je ne dis rien." A joke: do not log, flag or notify anyone.
2. Scripted answers: admin-editable records (triggers, answer, optional link or tour step). Accent-insensitive.
3. LLM, only if enabled: server-side controller, authenticated users only.
4. Fallback on no answer, out of scope, timeout, rate limit or any error. Returned by code, exactly: "Please
   excuse my ignorance, the Digital Transformation team is working on adding more intelligence to me once
   capacity allows it." Editable and translatable in Settings. The model returns a sentinel token when it cannot
   answer; map it to this message.

**LLM integration.** Settings: enabled (default off), base URL, API key (admin only), model, system prompt,
timeout, max tokens, per-user rate limit, global daily cap. Development default base URL
`https://integrate.api.nvidia.com/v1`; provider swappable through settings alone, including self-hosted vLLM or
Ollama. A slow provider must not tie up Odoo workers: short timeout (8 s default) and a cap on concurrent calls
that works across workers. Persona: friendly general chatbot, short answers, replies in the user's language, not
a work assistant. Show in the panel: "Ne partage aucune donnée personnelle ou professionnelle avec moi." Do not
persist conversations; usage counters only. Render model output as escaped text, no raw HTML.

**Order of work.** V1: character, onboarding, PDF, profanity reply, scripted answers, fallback, no LLM. V2: LLM.
Stop after each phase, show how to test, wait for the go.

**Definition of done (each phase).** Installs, upgrades and uninstalls cleanly on a fresh copy of the database.
Tests for profanity matching and false positives, scripted matching, fallback paths, rate limiting, and that the
outgoing LLM payload contains only the system prompt and the user's message. Verified in the browser on desktop
and a mobile viewport, as a normal employee and as an admin, with no console errors. A short README: install,
configure, rollback.
