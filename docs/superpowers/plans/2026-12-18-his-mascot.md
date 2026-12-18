# his_mascot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One addon `his_mascot`: two floating buttons (mascot + Guide), a first-login greeting with a five-stop spotlight tour, the PDF guide in a modal, and a chat that answers by rule (profanity joke, scripted answers, fallback) in V1 and by an optional OpenAI-compatible LLM in V2.

**Architecture:** Server: four small models (word list, answers, tour steps, usage), one private pipeline `his.mascot.pipeline._reply(text)`, two controllers. Pure helpers in `tools/` with no Odoo import (`text.py`, `llm.py`). Client: one `main_components` entry shipped only in `web.assets_backend`, a service holding the state, Odoo's `Dialog` + the shipped PDF.js viewer, driver.js vendored and lazy-loaded for the tour.

**Tech Stack:** Odoo 19.0 Community (build 20261203), Owl, SCSS, Python `TransactionCase` / `HttpCase`, `requests`, PostgreSQL advisory locks, driver.js 1.x (vendored).

**Spec:** `docs/superpowers/specs/2026-12-18-his-mascot-design.md` (findings with file paths in section 2, the user's brief in Appendix A). Read both before any task.

## Gates (do not cross one without the user's word)

**G0 and G1 were given by the user on 2026-12-18** (plan approved, zellij ring validated). V1 runs from Task 1 to Task 8 without waiting; G2 to G4 still hold.

| Gate | Opens |
|---|---|
| G0: the user approves this plan | Tasks 1 to 3 (server only) |
| G1: the user has validated the character. Direction given on 2026-12-18: the zellij ink ring, assets in `docs/superpowers/specs/2026-12-18-his-mascot-assets/` (read its README). It is **validated only when the user says so** | Tasks 4 to 8 (all client UI). **No placeholder mascot, no invented character, no redrawn ring.** |
| G2: end of V1 (Task 8) | Stop. Hand over the test steps of Task 8. Wait. |
| G3: the user's go for V2 | Tasks 9 to 11 |
| G4: end of V2 (Task 11) | Stop. Hand over the test steps of Task 11. |

## Global Constraints

- Worktree `/home/endeavor/Git/his-odoo-addons/.worktrees/mascot`, branch `feature/his-mascot`. Never work in the main checkout. Commit per task: `[ADD]/[IMP] his_mascot : ...`, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Push and open a PR only at G2 and G4, when the user says so.
- Local and staging only. **Never production.** Staging install (`odoo-upgrade his_mascot --install`) only on the user's word.
- No change to Odoo core, to `web_responsive`, or to any other module of this repo except `.github/workflows/ci.yml` (append `his_mascot` to `MODULES`) and `docs/HANDOFF.md` (one paragraph at G2 and G4).
- Before writing an Owl import, a registry key, a route `type=`, an xpath or a selector, read it in the installed source (`docker run --rm --entrypoint bash his-odoo:py3o -c "cat /usr/lib/python3/dist-packages/odoo/addons/<path>" | cat`). Spec section 2 gives the paths; treat them as leads to confirm, not as truth.
- Manifest: `"name": "HIS Mascot"`, `"version": "19.0.1.0.0"` (V2: `19.0.2.0.0`), `"license": "LGPL-3"`, `"author": "Groupe HIS-HTC-IRA"`, `"category": "Productivity"`, `"depends": ["base_setup", "web", "his_theme"]`, `"uninstall_hook": "uninstall_hook"`. All JS/SCSS/XML assets under `web.assets_backend` **only**. No dependency on `mail`, `hr`, `his_hr_space`, `web_responsive`, `point_of_sale`.
- Source strings in English, no accented French in sources; every term in `i18n/fr.po` and `i18n/ar.po` (`his_access_base/tests/test_langue_interface.py` fails CI otherwise). Generate the skeleton by export, never by hand.
- Exact copy (these go verbatim; `fr.po` holds the French):

  | Source (English) | `fr.po` |
  |---|---|
  | `Noted. I am filing a report to Mr Bounoua, CIO, with HR in copy...` | `C'est noté. Je fais un rapport à M. Bounoua, DSI, avec les RH en copie...` |
  | `...fine, this time I will say nothing.` | `...bon, pour cette fois je ne dis rien.` |
  | `Do not share any personal or professional data with me.` | `Ne partage aucune donnée personnelle ou professionnelle avec moi.` |
  | `Please excuse my ignorance, the Digital Transformation team is working on adding more intelligence to me once capacity allows it.` | a faithful French translation (spec, open question 1) |

- SCSS: no `font-family`; colours from `his_theme` tokens; logical properties only (`inset-inline-end`, `margin-inline-start`), never `left`/`right`; radius 0 on controls, the two floating buttons are round. Every animation ends under `@media (prefers-reduced-motion: reduce)`.
- Never log, store or forward a chat message, on any path. Logs may carry an exception class name and an HTTP status, nothing else. No secret in code, Git, logs or any payload sent to the browser.
- Model output and scripted text are rendered with `t-esc` only. Never `t-out`, `markup()` or `innerHTML`.
- Tests: `~/sod-fix/t.sh mascot <worktree> his_mascot /his_mascot`; check the test classes appear in the log (a module missing from the list reports "0 failed" with nothing run). All test classes `@tagged("post_install", "-at_install")`. Prove each new test by seeing it fail first.
- Lint before each commit: `~/sod-fix/lint.sh` from the worktree root (ruff 0.16.7 + format, pylint-odoo, eslint).

## Review Focus

1. **Esc while focus is inside the PDF viewer iframe**: the modal must close. Key events inside an iframe do not reach Odoo's hotkey service (Task 6, step 3 and its browser check).
2. **A clean word that contains a listed word, and a listed word in disguise**: `concours`, `député`, `calcul` must pass; `MEEERDE !!`, an Arabic word with a glued prefix (`والكلب`) and `9a7ba` must match (Task 1 tests).
3. **The user hid the mascot**: there must be a visible way back, and Odoo's chat bubbles must drop back to their normal place (Task 4 test steps).
4. **Provider answers 200 with something that is not the expected JSON, or drips bytes forever**: fallback within the deadline, worker freed (Task 9 tests `test_complete_garbage`, `test_complete_deadline`).
5. **A tour with no visible stop** (phone, restricted user, no PDF uploaded): a toast and no empty overlay, and the greeting does not come back (Task 7 test steps).

---

## V1, server (after G0)

### Task 1: Module, text helpers, word list, scripted answers, pipeline, message route

**Files:**
- Create: `his_mascot/__init__.py`, `__manifest__.py`, `hooks.py`, `tools/__init__.py`, `tools/text.py`
- Create: `models/__init__.py`, `models/his_mascot_badword.py`, `models/his_mascot_answer.py`, `models/his_mascot_pipeline.py`
- Create: `controllers/__init__.py`, `controllers/main.py`
- Create: `security/ir.model.access.csv`, `data/his_mascot_badword_data.xml`, `data/his_mascot_answer_data.xml` (both `noupdate="1"`)
- Create: `views/his_mascot_badword_views.xml`, `views/his_mascot_answer_views.xml`, `views/menus.xml`
- Test: `tests/__init__.py`, `tests/test_text.py`, `tests/test_pipeline.py`, `tests/test_module.py`

**Interfaces (produced):**
- `tools/text.py` (imports only `re`, `unicodedata`):
  - `normalize(text: str, collapse_runs: bool = False) -> str`: lower case; NFKD and drop Latin combining marks; drop Arabic diacritics U+064B..U+0652, U+0670 and tatweel U+0640; map `أإآٱ`→`ا`, `ى`→`ي`, `ة`→`ه`; when `collapse_runs`, any run of the same character becomes one.
  - `tokens(text: str, collapse_runs: bool = False) -> list[str]`: `re.findall(r"[^\W_]+", normalize(...))` (digits stay inside words: `9a7ba` is one token).
  - `ar_variants(token: str) -> set[str]`: the token, and the token without a leading `و`, without a leading `ال`, without both.
  - `has_phrase(haystack: list[str], needle: list[str]) -> bool`: contiguous token sequence.
- `his.mascot.badword`: `name` Char required, `lang` Selection `fr` / `ar` / `dz_ar` / `dz_latn`, `active`. `@api.model _matches(text: str) -> bool`: tokens with `collapse_runs=True` on both sides; single-token entries match against the token set extended by `ar_variants`; multi-token entries with `has_phrase`. ACL: `base.group_system` full, nobody else (the pipeline reads with `sudo()`).
- `his.mascot.answer`: `sequence` (default 10), `name` Char required, `kind` Selection `scripted` (default) / `fallback`, `triggers` Text (one per line), `answer` Text required `translate=True`, `link_url` Char, `link_label` Char `translate=True`, `tour_step_id` (added in Task 2), `active`. Constraint: `link_url` is empty, or starts with `https://`, or starts with `/` and not `//`. `@api.model _match(text: str) -> recordset` (0 or 1): scripted, active, by `sequence, id`; a trigger line matches when `has_phrase(tokens(text), tokens(line))`. ACL as above.
- `his.mascot.pipeline` (AbstractModel), constants `MAX_CHARS = 500`, `JOKE_DELAY_MS = 3000`, `FALLBACK` (the English sentence of Global Constraints, wrapped for translation). `@api.model _reply(text) -> dict`, one of:
  - `{"kind": "joke", "messages": [str, str], "delay": 3000}`
  - `{"kind": "scripted", "text": str, "link_url": str | False, "link_label": str | False, "tour_step_id": int | False}`
  - `{"kind": "fallback", "text": str}`
  - plus `_fallback() -> dict`: the `answer` of XML id `his_mascot.answer_fallback` if present and non-empty, else `FALLBACK`.
- Route `POST /his_mascot/message` (`auth="user"`, JSON-RPC route type as v19 names it), signature `message(self, text)`, nothing else accepted. Non-internal user: `AccessDenied`. Returns `_reply(text)`.
- `hooks.py`: `uninstall_hook(env)` deletes `ir.config_parameter` rows whose key starts with `his_mascot.`.

- [ ] **Step 1: failing tests, `tests/test_text.py`** (plain `TransactionCase`, no data needed):
  ```python
  def test_normalize(self):
      self.assertEqual(normalize("Déjà  VU"), "deja  vu")
      self.assertEqual(normalize("مَرْحَبـــا"), "مرحبا")
      self.assertEqual(normalize("إلى أين"), "الي اين")
      self.assertEqual(normalize("meeerde", collapse_runs=True), "merde")


  def test_tokens_keep_arabizi_digits(self):
      self.assertEqual(tokens("wach 9a7ba, 3lach?"), ["wach", "9a7ba", "3lach"])


  def test_has_phrase(self):
      self.assertTrue(has_phrase(["a", "b", "c"], ["b", "c"]))
      self.assertFalse(has_phrase(["a", "b", "c"], ["a", "c"]))


  def test_ar_variants(self):
      self.assertEqual(ar_variants("والكلب"), {"والكلب", "الكلب", "كلب"})
  ```
- [ ] **Step 2: failing tests, `tests/test_pipeline.py`.** `setUp` creates its own words (`con`, `pute`, `merde`, `9a7ba`, `كلب`, phrase `ta gueule`) and answers; it does not depend on seed data. Assertions:
  - profanity true for: `"Merde"`, `"MEEERDE !!"`, `"t'es con"`, `"9a7ba"`, `"يا والكلب"`, `"ta  gueule"`; false for: `"concours"`, `"le député"`, `"une dispute"`, `"calcul"`, `"connexion"`, `"gueule de bois"`.
  - `_reply("merde")` equals `{"kind": "joke", "messages": [<line 1>, <line 2>], "delay": 3000}` with the two English source lines of Global Constraints (the French is pinned in Task 8, once `fr.po` exists).
  - a message that matches both a word and a trigger returns `kind == "joke"` (order).
  - trigger `conge` matches `"Comment poser un congé ?"` (accent-insensitive) and not `"congeler"`; two matching answers: the lower `sequence` wins; result carries `link_url` / `link_label`.
  - `_reply("")`, `_reply("   ")`, `_reply("x" * 501)` and `_reply("zzz unknown")` return `kind == "fallback"`; with the fallback record deleted, `text` equals the English constant exactly; with the record edited, `text` equals the edit.
  - `with self.assertNoLogs("odoo.addons.his_mascot"): _reply("merde")`.
  - `link_url` constraint: `javascript:alert(1)`, `//evil.example`, `http://x` raise `ValidationError`; `/odoo/action-1` and `https://his.edu.dz` pass.
- [ ] **Step 3: failing tests, `tests/test_module.py`:**
  - `test_assets_backend_only`: the manifest's `assets` keys are exactly `{"web.assets_backend"}` (this is the "disabled in POS, website and portal" guarantee, spec section 2).
  - `test_uninstall_hook_removes_parameters`: set `his_mascot.x`, call `uninstall_hook(self.env)`, assert no `his_mascot.%` key remains and an unrelated key is untouched.
  - `test_message_route_internal_only` (`HttpCase`): an internal user gets a dict with `kind`; a portal user is refused; an anonymous call is refused.
- [ ] **Step 4:** run the tests, see them fail for the right reason.
- [ ] **Step 5:** implement the files above. Seed data: about 15 entries per `lang` value in `his_mascot_badword_data.xml` (mark the Darija ones with an XML comment `to review by a native speaker`); one `fallback` answer `his_mascot.answer_fallback`; six scripted answers: greeting (`bonjour`, `salut`, `salam`, `hello`, `السلام عليكم`), who are you, thanks, how to replay the tour, where is the guide, leave request (link to My Space left empty: no dependency).
- [ ] **Step 6:** admin views: list + form for both models, menu `Settings > Mascot` (`base.group_system`).
- [ ] **Step 7:** tests pass, lint, commit.

### Task 2: Tour steps as records

**Files:**
- Create: `models/his_mascot_tour_step.py`, `views/his_mascot_tour_step_views.xml`, `data/his_mascot_tour_step_data.xml` (`noupdate="1"`)
- Modify: `models/his_mascot_answer.py` (`tour_step_id` Many2one, `ondelete="set null"`), `security/ir.model.access.csv`, `views/menus.xml`
- Test: `tests/test_tour_steps.py`, `tests/test_upgrade_guard.py`

**Interfaces (produced):**
- `his.mascot.tour.step`: `sequence`, `name` Char required `translate=True` (title), `body` Text `translate=True`, `selector` Char required (any CSS selector list), `position` Selection `bottom` (default) / `top` / `start` / `end`, `open_apps` Boolean, `group_ids` Many2many `res.groups`, `active`. ACL: `base.group_system` full, `base.group_user` read.
- `@api.model get_steps() -> list[dict]`, keys `id, title, body, selector, position, open_apps`, in the caller's language, ordered by `sequence, id`, keeping a step when `group_ids` is empty or intersects the caller's groups (implied groups included).
- Seeded steps, in order (selectors confirmed in source first):

  | XML id | selector | `open_apps` |
  |---|---|---|
  | `step_apps` | `.o_grid_apps_menu__button` | no |
  | `step_my_space` | `a.o-app-menu-item[data-menu-xmlid="his_hr_space.menu_his_space_root"]` | yes |
  | `step_discuss` | `a.o-app-menu-item[data-menu-xmlid="mail.menu_root_discuss"]` | yes |
  | `step_profile` | `.o_user_menu` | no |
  | `step_guide` | `.o_his_mascot_guide` | no |

- [ ] **Step 1: failing tests.** `get_steps()` as a user without group G omits a step restricted to G and keeps it for a user with G; an archived step is omitted; titles come back in French for a `fr_FR` user; order follows `sequence`. `test_upgrade_guard.py` (same idea as `his_discuss/tests/test_upgrade_guard.py`): for each `(module, relative path, needle)` in a list, the needle is in the installed file when the module is installed; entries: `o_grid_apps_menu__button` and `o-app-menu-item` in `web_responsive`, `o_user_menu` in `web/static/src/webclient/user_menu/user_menu.xml`, `main_components` in `web/static/src/core/main_components_container.js`, `mail-ChatHub-bubbles-bottomLift` in `mail` (path to find), `hidePDFJSButtons` in `web/static/src/core/utils/pdfjs.js`. One test proves the checker can fail (fake needle).
- [ ] **Step 2:** run, see them fail. **Step 3:** implement. **Step 4:** pass, lint, commit.

### Task 3: Per-user flags, guide PDF, Settings, session info

**Files:**
- Create: `models/res_users_settings.py`, `models/res_company.py`, `models/res_config_settings.py`, `models/ir_http.py`, `views/res_config_settings_views.xml`
- Modify: `controllers/main.py`
- Test: `tests/test_guide.py`, `tests/test_settings.py`

**Interfaces (produced):**
- `res.users.settings`: `his_mascot_onboarding_done` Boolean; `his_mascot_display` Selection `shown` (default) / `minimized` / `hidden`. Client access: `user.settings.his_mascot_*`, `user.setUserSettings(key, value)`.
- `res.company`: `his_mascot_guide_pdf` Binary `attachment=True`, `his_mascot_guide_filename` Char. Constraint: content, once decoded, starts with `%PDF-`.
- `res.config.settings`: `his_mascot_guide_pdf` / `his_mascot_guide_filename` related to `company_id`, `readonly=False`; `his_mascot_fallback_id` Many2one `his.mascot.answer` defaulting to `his_mascot.answer_fallback`; `his_mascot_fallback_message` Text related to `his_mascot_fallback_id.answer`, `readonly=False`. A "Mascot" block in General Settings, visible to `base.group_system`.
- Route `GET /his_mascot/guide` (`auth="user"`, internal users only), query `download=1` for an attachment disposition. Streams the current company's PDF with `ir.binary._get_stream_from`, mimetype forced to `application/pdf`; 404 when none.
- `session_info()` gains, for internal users only, `his_mascot = {"has_guide": bool, "llm": False}` (`llm` becomes real in Task 10).

- [ ] **Step 1: failing tests.** Guide: admin uploads a 1-page PDF through `res.config.settings`; an internal user GETs 200, `Content-Type: application/pdf`, body starts with `%PDF-`; `download=1` gives `attachment`; a portal user and an anonymous visitor are refused; no PDF gives 404; uploading a PNG raises `ValidationError`. Settings: a plain employee can write `his_mascot_onboarding_done` on their own settings through `set_res_users_settings` and cannot on someone else's; `session_info()["his_mascot"]["has_guide"]` follows the upload; editing `his_mascot_fallback_message` in Settings changes `_fallback()["text"]`.
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass, lint, commit.
- [ ] **Step 5 (server V1 done):** on a fresh copy of the local base, install, `-u his_mascot`, uninstall from a shell (`button_immediate_uninstall`), then assert by SQL: no `his_mascot` row in `ir_model_data`, no `his_mascot.%` in `ir_config_parameter`, no `his_mascot_%` column on `res_users_settings` and `res_company`, tables `his_mascot_%` gone. Keep the commands for the README.

---

## V1, client (after G1)

Shared service, defined in Task 4 and used by Tasks 5 to 7: `registry.category("services").add("his_mascot", …)` exposing a reactive `state = { display, panelOpen, mood, busy }` (`mood` in `idle | waving | pointing | thinking | shocked`) and `setDisplay(value)`, `setMood(mood)`, `togglePanel()`, `openGuide()`, `startTour(stepId = null)`, `send(text) -> Promise<reply>`.

### Task 4: The two buttons, the five states, minimise and hide

**Files:**
- Create: `static/src/mascot/mascot_service.js`, `static/src/mascot/mascot.js`, `mascot.xml`, `mascot.scss`, `static/src/mascot/user_menu_item.js`
- Create: `static/src/img/mascot/ring.svg`, `splash.svg`, `ring-button.svg`, `splash-button.svg`, `zellij.svg` (copied unchanged from `docs/superpowers/specs/2026-12-18-his-mascot-assets/`), `static/src/img/mascot/README.md` (how an illustrator replaces them: same five names; ring and splash square, black on transparent, ring centred, splash drawn at the lower right of the same box; `zellij.svg` a seamless tile twice as wide as high)

**Decisions:**
- `registry.category("main_components").add("his_mascot.Mascot", { Component: Mascot })`; rendered only when `session.is_internal_user`.
- Root `.o_his_mascot` fixed at `inset-inline-end: 25px; bottom: 10px; z-index: 20`, a column: Guide button `.o_his_mascot_guide` on top (book icon, only when `session.his_mascot.has_guide`), mascot button `.o_his_mascot_btn` below, holding the ring markup of `mascot.css` (a wrapper, a ring layer and a splash layer, each with a fill child) whose class follows `state.mood`. Port `mascot.css` of the assets folder to SCSS as it is (same `@property` rules, keyframes and reduced-motion rule), renaming the classes under `o_his_mascot_` only; bold cuts in the button, normal cuts at 96 px in the panel header and the greeting. Three rules the user set and that must survive the port: the inside of the ring stays empty; **the ring never rotates, only the splash travels along it**; the tiles inside the splash stay upright and aligned with the ring's. For `pointing`, set `--a` from the direction of the tour target (0deg = lower right, clockwise) instead of the fixed 180deg of the demo.
- While `display == "shown"`, the body carries `o_his_mascot_on`, and `mascot.scss` sets `--mail-ChatHub-bubbles-bottomLift` under that class to the height of the stack plus 10 px, with enough specificity to beat `mail`'s `.o-liftUp` and `.o-mobile` values (read `chat_hub.scss` first).
- `display == "minimized"`: one 28 px tab on the edge, click restores. `display == "hidden"`: nothing rendered. A user-menu entry (registry `user_menuitems`, also shown by the mobile burger menu) toggles between `hidden` and `shown`; its label says which.
- Hidden by CSS, without touching `mail`: `body:has(.o-mail-Discuss) .o_his_mascot` and `body:has(.o-mail-ChatWindow.o-mobile) .o_his_mascot`.

- [ ] **Step 1:** implement. **Step 2:** drive a browser (`~/sod-fix/ui/serve.sh`, `drv.mjs`) and look at screenshots, each in 1440×900 and 390×844: app grid; a form view with a chatter; a list view; one chat bubble open; one chat window open; Discuss (buttons absent, composer free); minimised; hidden then restored from the user menu (bubbles back at 10 px); user in `ar_001` (activate the language first). `/pos/ui` shows no mascot. Console clean. If the bubbles and the buttons still overlap in any of these, stop and report (spec 4.1).
- [ ] **Step 3:** emulate `prefers-reduced-motion: reduce`: nothing moves. Lint, commit.

### Task 5: Chat panel

**Files:** Create `static/src/chat/chat_panel.js`, `chat_panel.xml`, `chat_panel.scss`. Modify `mascot.xml`, `mascot_service.js`.

**Decisions:**
- Opens above the buttons, 360 px wide, full width as a bottom sheet under 768 px, closes on Esc and on its close button. Header: her name, minimise, hide. Under it, always visible: the privacy sentence of Global Constraints. Two quick actions: "Replay the tour", "Open the guide" (the second only with `has_guide`).
- Messages live in component state only: gone on reload, never in `localStorage`. List has `role="log"` and `aria-live="polite"`.
- Input `maxlength="500"`, disabled while `state.busy`. `send(text)` calls `/his_mascot/message` with `{ text }` and nothing else; a network or server error shows the fallback text from a translated client constant.
- `kind == "joke"`: mood `shocked`, show `messages[0]`, then typing dots and mood `thinking` for `delay` ms, then `messages[1]`, mood `idle`. `kind == "scripted"`: text, then a link (`<a t-att-href>`, `rel="noopener"`, new tab only for `https://`) and/or a button "Show me" calling `startTour(tour_step_id)`. Waiting for any reply: mood `thinking` and typing dots.

- [ ] **Step 1:** implement. **Step 2:** browser checks at both sizes, as an employee: greeting answer; a seeded bad word (line 1, dots for 3 s, line 2, and the server log shows nothing); unknown text gives the fallback; an answer containing `<b>x</b>` in its record shows the tags as text; server stopped mid-message gives the client fallback; Arabic user: panel on the left, text right-aligned. Console clean. Lint, commit.

### Task 6: Guide modal

**Files:** Create `static/src/guide/guide_dialog.js`, `guide_dialog.xml`, `guide_dialog.scss`. Modify `mascot_service.js` (`openGuide`).

**Decisions:**
- Odoo `Dialog`, `size: "xl"`, title "Guide". Body: one iframe on `/web/static/lib/pdfjs/web/viewer.html?file=<encodeURIComponent("/his_mascot/guide")>#pagemode=none`, the way `pdf_viewer_field.js` builds it. On iframe `load`, call core `hidePDFJSButtons(iframe, { hideDownload: true })`.
- Footer: "Download" (`<a href="/his_mascot/guide?download=1">`), "Open in browser" (`<a target="_blank">` on the **viewer URL**, so Android shows it instead of downloading), "Close".
- Step 3 below is Review Focus 1.

- [ ] **Step 1:** implement. **Step 2:** on iframe `load`, add a `keydown` listener on `iframe.contentDocument` that closes the dialog on `Escape` (same origin, so allowed).
- [ ] **Step 3:** browser checks at both sizes, employee and admin: opens over a form with unsaved changes and the form is intact after closing; Esc closes with focus on the page **and** after clicking inside the PDF; Download saves the file; Open in browser opens a tab that renders the PDF; fullscreen on the phone size; admin replaces the PDF in Settings and the modal shows the new one after reload. Console clean. Lint, commit.

### Task 7: Greeting and tour

**Files:**
- Create: `static/lib/driverjs/driver.js.iife.js`, `driver.css`, `LICENSE`, `VENDOR.md` (exact version, npm tarball sha256, date, "do not edit")
- Create: `static/src/tour/tour.js`, `tour.scss`, `static/src/tour/greeting.js`, `greeting.xml`
- Modify: `mascot_service.js` (`startTour`), `__manifest__.py` (the two lib files are **not** in the bundle: they are fetched with `loadJS` / `loadCSS` from `@web/core/assets` when a tour starts)

**Decisions:**
- driver.js: latest 1.x from npm (`npm pack driver.js`), IIFE build. If it cannot do one of the checks of step 2, fall back to an own Owl spotlight (spec 4.2 C) and say so in the hand-over.
- `startTour(stepId)`: `orm.call("his.mascot.tour.step", "get_steps")`; if any kept step has `open_apps`, open the app grid first when it is closed (click `.o_grid_apps_menu__button`); keep the steps whose first matching element exists and has a non-empty bounding box; none left: toast "Nothing to show here", set the onboarding flag if the greeting started it, and stop; else run driver.js with translated Next / Back / Done labels, mood `pointing` during the tour and `idle` after. `stepId` starts the tour at that step. `position` `start` / `end` map to left / right according to the text direction.
- `tour.scss` restyles the popover with `his_theme` tokens, radius 0, logical properties.
- Greeting: when `!user.settings.his_mascot_onboarding_done`, `display != "hidden"` and nothing was dismissed in this tab (`sessionStorage`), a small bubble beside her, mood `waving`: a welcome line, "Show me around", "No thanks", and a close cross. "Show me around" starts the tour and sets the flag when the tour ends or is left; "No thanks" sets the flag; the cross only dismisses for this tab.

- [ ] **Step 1:** vendor and implement.
- [ ] **Step 2:** browser checks at both sizes with a **new** employee account: greeting appears once; the five stops in order on desktop; on the phone size the profile stop is skipped silently; Esc leaves the tour; after it, a reload shows no greeting; "Replay the tour" in the panel runs it again; an employee without My Space skips that stop; with no PDF the guide stop is skipped; a restricted step is absent for a user outside its group; Arabic user: popovers on the correct side, arrows not inverted; a normal page load requests no `driverjs` file (network tab). Review Focus 5: a user for whom every stop is hidden gets the toast, not an overlay. Console clean.
- [ ] **Step 3:** lint, commit.

### Task 8: V1 closing (then gate G2)

**Files:** Create `i18n/fr.po`, `i18n/ar.po`, `README.md`. Modify `.github/workflows/ci.yml`, `docs/HANDOFF.md`.

- [ ] **Step 1:** export the terms (recipe in the `local-tour-image` note: the export loses terms in some cases, compare with a grep of `_t(` and `string=`), complete `fr.po` and `ar.po`, including the exact French of Global Constraints. Mark Arabic strings `to proofread` in the hand-over, not in the file.
- [ ] **Step 1b:** `tests/test_copy.py`, failing first: with `fr_FR` active and a `fr_FR` user, `_reply(<seeded bad word>)["messages"]` equals the two French lines of Global Constraints character for character, and the privacy sentence's French is present in `fr.po` as written there (read the file with `polib`).
- [ ] **Step 2:** `README.md`, one screen: what it is; install (local and staging commands); configure (upload the guide, edit steps, answers, words, fallback); rollback (uninstall, and what it removes: Task 3 step 5 list).
- [ ] **Step 3:** append `his_mascot` to `MODULES` in `ci.yml`; full CI replay `~/sod-fix/ci.sh mascot <snapshot worktree>`; the langue test passes for `his_mascot`.
- [ ] **Step 4:** fresh copy of the base: install, upgrade, uninstall, the SQL checks of Task 3 step 5 again, now with the client in place; after uninstall the web client loads with a clean console and the chat bubbles are back at their place.
- [ ] **Step 5:** final browser matrix, screenshots kept: {employee, admin} × {1440×900, 390×844} × {`fr_FR`, `ar_001`}: buttons, panel, joke, scripted answer, fallback, guide modal, tour.
- [ ] **Step 6:** commit. **Stop (G2).** Hand over: what was built, the test steps a person can follow in ten minutes on localhost, what was not checked, the open questions of spec section 8 still open.

---

## V2 (after G3)

### Task 9: LLM client, with no Odoo in it

**Files:** Create `tools/llm.py`. Test: `tests/test_llm_client.py`.

**Interfaces (produced)** (`tools/llm.py` imports only `json`, `time`, `requests`):
- `SENTINEL = "[[NO_ANSWER]]"`, `SENTINEL_RULE = "If you cannot or should not answer, reply with exactly [[NO_ANSWER]] and nothing else."`, `MAX_BODY = 65536`, `CONNECT_TIMEOUT = 3`.
- `build_payload(system_prompt: str, user_text: str, model: str, max_tokens: int) -> dict`, returning exactly:
  ```python
  {
      "model": model,
      "messages": [
          {"role": "system", "content": system_prompt + "\n" + SENTINEL_RULE},
          {"role": "user", "content": user_text},
      ],
      "max_tokens": max_tokens,
      "stream": False,
  }
  ```
- `complete(base_url: str, api_key: str, payload: dict, timeout: float) -> str | None`: POST `base_url.rstrip("/") + "/chat/completions"`; headers `Content-Type: application/json` and, only when `api_key` is non-empty, `Authorization: Bearer <key>`; `timeout=(CONNECT_TIMEOUT, timeout)`, `stream=True`, `allow_redirects=False`; reads the body in chunks and gives up when `time.monotonic()` passes the start plus `timeout`, or when more than `MAX_BODY` bytes arrive; returns `choices[0].message.content` stripped when the status is 200 and the JSON has that shape, else `None`. Never raises, never logs.

- [ ] **Step 1: failing tests** (patch `odoo.addons.his_mascot.tools.llm.requests.post`):
  - `test_payload_exact`: `build_payload("S", "hi", "m", 10)` equals the dict above with those values.
  - `test_module_imports_nothing_from_odoo`: parse `tools/llm.py` with `ast`; imported top-level names are a subset of `{"json", "time", "requests"}`.
  - `test_request_shape`: `complete("https://x/v1/", "K", payload, 8)` posts to `https://x/v1/chat/completions`; headers are exactly the two above; `json`/`data` decodes to `payload`; `allow_redirects` is False; empty key sends no `Authorization`.
  - `test_complete_ok`: a fake 200 response with the standard shape returns the content.
  - `test_complete_errors`: `requests.Timeout`, `requests.ConnectionError`, status 401, 429, 500 each return `None`.
  - `test_complete_garbage`: 200 with HTML, with `{}`, with `{"choices": []}`, with a non-string content each return `None`; a 200 body over `MAX_BODY` returns `None`.
  - `test_complete_deadline`: a fake response whose `iter_content` yields one byte per 0.2 s forever, `timeout=0.5`: returns `None` in under 1.5 s.
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass, lint, commit.

### Task 10: Settings, counters, concurrency cap, pipeline step 4

**Files:**
- Create: `models/his_mascot_usage.py`. Modify: `models/his_mascot_pipeline.py`, `models/res_config_settings.py`, `models/ir_http.py`, `views/res_config_settings_views.xml`, `security/ir.model.access.csv`, `__manifest__.py` (version `19.0.2.0.0`)
- Test: `tests/test_llm_pipeline.py`, `tests/test_llm_settings.py`

**Interfaces (produced):**
- Parameters (all `his_mascot.`-prefixed, system only): `llm_enabled` (default off), `llm_base_url` (default `https://integrate.api.nvidia.com/v1`), `llm_api_key`, `llm_model` (default empty), `llm_system_prompt`, `llm_timeout` (8), `llm_max_tokens` (300), `llm_user_hourly_limit` (20), `llm_daily_cap` (500), `llm_max_concurrent` (2).
- Default system prompt (a constant, used when the parameter is empty): `You are the welcome assistant of a university's staff portal. You are a friendly general chatbot, not a work assistant. Answer in the language of the user's message, in three sentences at most. You know nothing about the university's data, staff or procedures: never invent any.`
- Settings: the fields above in the Mascot block, `groups="base.group_system"`. The key is **write-only**: `his_mascot_llm_api_key` is a plain Char that `get_values` never fills and `set_values` stores only when non-empty; `his_mascot_llm_key_set` Boolean (computed) drives a "A key is stored" label; a button `action_his_mascot_clear_llm_key` removes it. Base URL must start with `http://` or `https://`.
- `his.mascot.usage`: `user_id` (required, cascade, indexed), `bucket` Datetime (start of the UTC hour), `count` Integer; SQL unique `(user_id, bucket)`; ACL `base.group_system` read. `@api.model _reserve(user_limit: int, daily_cap: int) -> bool`: in **its own cursor**, committed before returning: False when today's (UTC) total is at or over `daily_cap`; else `INSERT … ON CONFLICT (user_id, bucket) DO UPDATE SET count = usage.count + 1 WHERE usage.count < %s RETURNING count`, True when a row comes back. `@api.autovacuum` deletes buckets older than 90 days. A list view under `Settings > Mascot > Usage` (user, hour, count).
- Pipeline: `LOCK_KEY = 1296126787`, `MAX_ANSWER_CHARS = 1500`. `_acquire_slot(n: int) -> bool`: `pg_try_advisory_xact_lock(LOCK_KEY, slot)` for slot 1..n on `self.env.cr`, True at the first success. `_llm_reply(text: str) -> str | None`: None unless enabled and base URL and model are set; then slot, then `_reserve`, then `llm.complete(...)`; None when the result is None, empty, or contains `SENTINEL`; else the text cut at `MAX_ANSWER_CHARS`. `_reply` inserts step 4 between scripted and fallback: `{"kind": "llm", "text": str}`. On any failure log `type(exc).__name__` at warning level, nothing else.
- `session_info()["his_mascot"]["llm"]` is True only when enabled and fully configured.

- [ ] **Step 1: failing tests, `tests/test_llm_pipeline.py`** (patch `requests.post`; a helper turns the LLM on with test parameters; the test user has a distinctive name, login and e-mail):
  - `test_payload_holds_only_prompt_and_message`: after `_reply("hello there")`, the posted JSON equals `build_payload(<system prompt>, "hello there", <model>, <max tokens>)`; the serialised request (URL, headers, body) contains none of the user's name, login, e-mail, id, nor any group name.
  - `test_disabled_never_calls`: LLM off, or model empty: `requests.post` not called, fallback returned.
  - `test_order`: a bad word and a scripted trigger never reach `requests.post`.
  - `test_fallback_paths`: timeout, 429, 500, garbage, empty content, content `"[[NO_ANSWER]]"`, content `"Sorry [[NO_ANSWER]]"`: each returns `kind == "fallback"` with the fallback text.
  - `test_user_hourly_limit`: limit 2: two `llm` replies, the third is the fallback and `requests.post` was called twice; another user still gets an answer.
  - `test_daily_cap`: cap 1 across two users: the second user's call is the fallback.
  - `test_concurrency_cap`: `llm_max_concurrent = 2`; two extra cursors from `self.registry.cursor()` each take one slot with the same lock call; `_reply` returns the fallback, `requests.post` is not called, and no usage is counted; after the two cursors close, `_reply` gets through.
  - `test_long_answer_cut`: a 5000-character answer comes back with 1500.
  - `test_nothing_logged`: `assertNoLogs` at INFO on a success; on a timeout the only record contains the exception class name and no word of the message.
  - (`_reserve` commits in its own cursor: clean its rows in `tearDown`.)
- [ ] **Step 2: failing tests, `tests/test_llm_settings.py`:** after saving a key, `res.config.settings` `default_get` and a `read` of a new settings record contain no key and `his_mascot_llm_key_set` is True; saving Settings again with the field empty keeps the stored key; the clear button removes it; a non-admin cannot read `ir.config_parameter`; `session_info()` contains neither the key nor the base URL; `ftp://x` as base URL is refused; `uninstall_hook` removes all ten parameters.
- [ ] **Step 3:** fail. **Step 4:** implement. **Step 5:** pass, lint, commit.

### Task 11: V2 closing (then gate G4)

**Files:** Modify `i18n/fr.po`, `i18n/ar.po`, `README.md`, `docs/HANDOFF.md`, `static/src/chat/chat_panel.js` only if `kind == "llm"` needs anything `scripted` text does not.

- [ ] **Step 1:** new terms in both `.po` files; README gains: the ten settings, how to point at NVIDIA, at vLLM and at Ollama (base URL, model, empty key for Ollama), the concurrency design in five lines (spec 4.3), what is counted and for how long, and the data-protection warning of spec risk 1.
- [ ] **Step 2:** fresh copy: install at `19.0.1.0.0` (the G2 commit), upgrade to `19.0.2.0.0`, uninstall, SQL checks (now including `his_mascot_usage`).
- [ ] **Step 3:** live check on localhost only, with a key the **user** supplies in Settings at that moment (never in a file, a command line or a log): a French question answered in French, an Arabic one in Arabic, a refusal mapped to the fallback, base URL pointed at a closed port (fallback in about 3 s), at a server that never answers (`nc -l`, fallback at 8 s, a second browser tab keeps working meanwhile). Without a key from the user, run this step against a 20-line local fake server and say so.
- [ ] **Step 4:** browser matrix of Task 8 step 5 again, plus the Settings screen as admin (key field empty after save) and as an employee (no Mascot block).
- [ ] **Step 5:** full CI replay, commit. **Stop (G4).** Hand over as at G2.

---

## Requirement map (brief to task)

| Brief | Task |
|---|---|
| No core changes, clean uninstall | Global Constraints; 1 (hook), 3 step 5, 8 step 4, 11 step 2 |
| Local or staging only | Global Constraints |
| No inference, no framework, `requests` | 9 |
| No path to business data, enforced in code | 9 (`test_module_imports_nothing_from_odoo`, `test_payload_exact`), 10 (`test_payload_holds_only_prompt_and_message`) |
| No secrets in code, Git, logs, browser | 10 (write-only key, `test_llm_settings`), 11 step 3 |
| French by default, translatable, RTL | Global Constraints; 8 step 1 and 5 |
| Character, five states, swappable, reduced motion | G1; 4 |
| Two buttons, not covering, off in POS, minimise / hide | 4; 1 (`test_assets_backend_only`) |
| `onboarding_done`, greeting, skippable, replayable | 3, 7, 5 |
| Spotlight tour, editable steps, groups, silent skip | 2, 7 |
| PDF modal, three actions, Esc, PDF.js, admin-replaceable | 3, 6 |
| Profanity, scripted, fallback, order | 1, 5 |
| LLM settings, swappable provider | 10, 11 step 1 |
| Timeout, cross-worker cap | 9 (`test_complete_deadline`), 10 (`test_concurrency_cap`) |
| Persona, privacy sentence, no persistence, escaped output | 10 (default prompt), 5 |
| Rate limit, daily cap, usage counters only | 10 |
| README; install / upgrade / uninstall; browser checks | 8, 11 |
