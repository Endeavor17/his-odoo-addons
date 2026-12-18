# his_mascot V3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Zellij answers ERP questions with the user's own data through five read-only helpers chosen by an
OpenAI-compatible model that never receives ERP data, plus labelled small talk under code-enforced controls.

**Architecture:** One model call per message with plain `requests` (`tools/llm.py`, no Odoo import). The model
returns a helper name or a short text. Odoo validates it and runs the helper with the user's own rights, then
renders a card that is never sent back to the model. The V1 pipeline (`his.mascot.pipeline._reply`) gains the
model step between the scripted answers and the fallback.

**Tech Stack:** Odoo 19.0 Community, Python `requests`, PostgreSQL advisory locks, Owl. No new package.

**Spec:** `docs/superpowers/specs/2026-12-18-his-mascot-v3-design.md` (read whole; section 4 is the core rule,
section 5 the helpers and the review calls, section 7 the reply controls). V1 spec and module for context:
`docs/superpowers/specs/2026-12-18-his-mascot-design.md`, `his_mascot/`.

## Global Constraints

- Branch `feature/his-mascot-v3` from `origin/docs/mascot-v3-design` (it holds the spec and this plan), worktree
  `.worktrees/mascot-v3`. Commit per task: `[IMP] his_mascot : ...`, ending with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never production.
- Manifest version `19.0.2.0.0`. Depends stays `["base_setup", "web", "his_theme"]`: helpers find their models in the
  registry (`model in env`), never import HR, purchase or helpdesk code.
- No new Python package; `tools/llm.py` imports only `json`, `time`, `requests`.
- Never log, store or forward a typed message or a card; logs carry an exception class name or an HTTP status only.
  No secret in code, Git, logs, or anything sent to the browser.
- The provider payload holds only: the system prompt, the typed text, the offered tools, `model`, `max_tokens`,
  `temperature: 0.3`, `tool_choice: "auto"`, `stream: false`. Nothing from a record, nothing about the user.
- English source strings, complete `fr.po` and `ar.po`. Exact source copy:
  - label: `Chat, not from the ERP`
  - hint: `Ask me about your leave, your requests, or where to find a screen.`
  - banner when the model is on: `Do not type personal or professional details: what you write goes to an external service.`
  - `answer_who` (new): `I am Zellij, the welcome guide of the HIS portal. I can show you your own leave, requests and to-dos, and only what you can already open.`
  - `step_my_space` body (new): `Your own corner: leave, to-dos and requests.`
  - default persona: `You are Zellij, the friendly welcome guide of a university's staff portal. You chat briefly and kindly.`
  - fixed rules (appended in code, not editable, not translated): `Reply in the language of the user's message, in three sentences at most. Never state facts about the user, their data, the university or the ERP: call a tool, or reply exactly [[NO_ANSWER]]. Never write links or numbers.`
- Defaults: `llm_enabled` off; `llm_base_url` `https://integrate.api.nvidia.com/v1`; `llm_model` empty;
  `llm_timeout` 8; `llm_max_tokens` 300; `llm_user_hourly_limit` 20; `llm_daily_cap` 500; `llm_max_concurrent` 2;
  model groups empty (nobody). Connect timeout 3 s, body cap 65536 bytes, text cap 600 characters,
  `LOCK_KEY = 1296126787`, sentinel `[[NO_ANSWER]]`.
- Tests: `BASE=mascot_base ~/sod-fix/tm.sh v3 <worktree> his_mascot his_access_base "/his_mascot,/his_access_base"`
  (`his_access_base` is updated so the access-policy and language tests run; the `his_person_core` language lines
  are a known local-base artefact, nothing else may fail). Check the test classes appear in the log. Every test class
  is `@tagged("post_install", "-at_install")`; prove each new test failing first. Lint `~/sod-fix/lint.sh` and
  `npx --no-install eslint his_mascot`.
- Before writing an import, a field name or a selector, read it in the installed source (`~/odoo19-src/`) or the
  repo module it belongs to.

## Review Focus

1. **A model that answers with a helper not offered to this user, or with arguments shaped to escape** (a 500-char
   query, extra keys, a JSON string instead of an object): no helper runs, fallback (Task 4 test
   `test_route_validation`).
2. **A user with no My Space access** (no employee, or not in `his_hr_leave.group_hr_employee`): `my_leave`,
   `my_todo` and the My Space part of `my_requests` are not offered, so nothing raises (Task 3 test
   `test_helpers_offered_by_access`).
3. **A reply mixing languages and digits in Arabic script** (`عندك ١٢ يوم`): refused like Western digits (Task 4 test
   `test_reply_controls`).
4. **The provider down for a day**: every message ends on the V1 fallback within the deadline, the counters do not
   grow for calls that never left (Task 2 `test_complete_errors`, Task 4 `test_concurrency_cap`).
5. **An admin edits `answer_who` or the tour step before upgrading**: the migration keeps the admin's text (Task 1
   test `test_migration_keeps_edited_records`).

---

### Task 1: Settings, groups, persona, banner flag, V1 texts migration

**Files:**
- Create: `his_mascot/migrations/19.0.2.0.0/post-migrate.py`, `his_mascot/tests/test_llm_settings.py`
- Modify: `__manifest__.py` (version), `models/res_config_settings.py`, `models/res_company.py`, `models/ir_http.py`,
  `models/his_mascot_answer.py` (kind `persona`), `data/his_mascot_answer_data.xml` (`answer_persona`, new
  `answer_who` text), `data/his_mascot_tour_step_data.xml` (new body), `views/res_config_settings_views.xml`,
  `hooks.py` (nothing to add if the prefix rule already covers the parameters: check)

**Interfaces (produced):**
- Parameters `his_mascot.llm_*` as in Global Constraints (`config_parameter=` fields on `res.config.settings`,
  `groups="base.group_system"`).
- `res.config.settings.his_mascot_llm_api_key` Char, not a `config_parameter` field: `get_values` never fills it,
  `set_values` stores it in `his_mascot.llm_api_key` only when non-empty; `his_mascot_llm_key_set` Boolean computed;
  button method `action_his_mascot_clear_llm_key()`. Base URL must start with `http://` or `https://`
  (`ValidationError`).
- `res.company.his_mascot_llm_group_ids` Many2many `res.groups` (relation `his_mascot_llm_group_rel`); related on
  settings, `readonly=False`.
- `his.mascot.answer.kind` gains `persona`; record `his_mascot.answer_persona` holds the default persona
  (translatable, editable from Settings like the fallback).
- `his.mascot.pipeline._llm_config() -> dict | None`: `None` unless enabled and base URL and model are set; else
  `{"base_url", "api_key", "model", "timeout", "max_tokens", "hourly", "daily", "concurrent"}` read with sudo.
- `his.mascot.pipeline._llm_on_for(user) -> bool`: config present and the user in `his_mascot_llm_group_ids`
  (implied groups count).
- `session_info()["his_mascot"]["llm"]` = `_llm_on_for(env.user)`; never contains the key or the base URL.

- [ ] **Step 1: failing tests `test_llm_settings.py`:** key never comes back (`default_get`, `read` of a new
  settings record, `session_info`); saving with an empty field keeps the stored key; the clear button removes it;
  `ftp://x` refused; a non-admin cannot read `ir.config_parameter` `his_mascot.llm_api_key`; `_llm_config()` is None
  when disabled, when the model is empty, when the base URL is empty; `llm` flag false outside the groups, true inside;
  `uninstall_hook` removes every `his_mascot.llm_*` parameter; `test_migration_keeps_edited_records`: run the
  migration's `migrate(cr, "19.0.1.0.0")` twice, once on an untouched `answer_who` (rewritten, fr and ar too) and once
  on an edited one (kept).
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** implement. The migration rewrites `answer_who.answer` and `step_my_space.body` only when the
  English value still equals the V1 text, and then sets their fr and ar values with
  `update_field_translations` (the strings are copied from the new `fr.po` / `ar.po` entries: write those two
  entries in the catalogues now). Settings block: model on/off, base URL, model, key (with "A key is stored" and
  "Remove key"), timeout, max tokens, limits, groups, persona text, link to the Helpers list (Task 3 adds the
  action; add the button in Task 3).
- [ ] **Step 4:** pass, lint, commit.

### Task 2: The provider client (`tools/llm.py`)

**Files:** Create `his_mascot/tools/llm.py`, `his_mascot/tests/test_llm_client.py`.

**Interfaces (produced):**
- `SENTINEL = "[[NO_ANSWER]]"`, `MAX_BODY = 65536`, `CONNECT_TIMEOUT = 3`, `TEMPERATURE = 0.3`.
- `build_payload(system_prompt: str, user_text: str, model: str, max_tokens: int, tools: list[dict]) -> dict`
  returning exactly `{"model", "messages": [{"role": "system", ...}, {"role": "user", ...}], "tools", "tool_choice":
  "auto", "max_tokens", "temperature": 0.3, "stream": False}`; when `tools` is empty, the keys `tools` and
  `tool_choice` are absent.
- `tool_spec(name: str, description: str, parameters: dict) -> dict`: `{"type": "function", "function": {...}}`.
- `complete(base_url: str, api_key: str, payload: dict, timeout: float) -> dict | None`: POST
  `base_url.rstrip("/") + "/chat/completions"`, headers `Content-Type: application/json` plus `Authorization:
  Bearer <key>` only when the key is non-empty, `timeout=(CONNECT_TIMEOUT, timeout)`, `stream=True`,
  `allow_redirects=False`; reads chunks against a `time.monotonic()` deadline and `MAX_BODY`; returns
  `{"tool": str, "arguments": dict}` for the first tool call (arguments decoded from their JSON string; a
  non-object is `None`), else `{"text": str}` stripped, else `None`. Never raises, never logs.

- [ ] **Step 1: failing tests** (patch `odoo.addons.his_mascot.tools.llm.requests.post`): `test_payload_exact` (with
  and without tools); `test_module_imports_nothing_from_odoo` (ast: top-level imports subset of `{"json", "time",
  "requests"}`); `test_request_shape` (URL, exactly the two headers, empty key sends no `Authorization`,
  `allow_redirects` False, body decodes to the payload); `test_complete_text`; `test_complete_tool_call`
  (`arguments` `'{"query": "conge"}'` → `{"tool": "find_menu", "arguments": {"query": "conge"}}`; arguments `'[1]'` →
  None; arguments `'not json'` → None); `test_complete_errors` (Timeout, ConnectionError, 401, 429, 500 → None);
  `test_complete_garbage` (HTML, `{}`, `{"choices": []}`, non-string content, body over `MAX_BODY` → None);
  `test_complete_deadline` (one byte per 0.2 s forever, timeout 0.5 → None in under 1.5 s).
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass, lint, commit.

### Task 3: Helpers and their records

**Files:**
- Create: `his_mascot/helpers/__init__.py`, `helpers/base.py`, `helpers/menus.py`, `helpers/space.py`,
  `helpers/requests_.py`, `models/his_mascot_helper.py`, `data/his_mascot_helper_data.xml` (`noupdate="1"`),
  `views/his_mascot_helper_views.xml`, `tests/test_helpers.py`
- Modify: `models/__init__.py`, `security/ir.model.access.csv` (system only), `views/menus.xml`,
  `views/res_config_settings_views.xml` (Helpers button), `tests/test_upgrade_guard.py` (needles below)

**Interfaces (produced):**
- `helpers.base.Helper`: class attributes `name: str`, `description: str` (English, sent to the model), `parameters:
  dict` (JSON schema object; strings only, `maxLength` 100, `additionalProperties: false`), `models: tuple[str, ...]`;
  methods `available(env) -> bool` (every model in `env` and `env[m].has_access("read")`; My Space helpers also need
  `env.user.employee_id`), `run(env, **arguments) -> dict` (a card).
- Card: `{"kind": "card", "title": str, "lines": [{"label": str, "value": str, "url": str | False}], "link": {"url":
  str, "label": str} | False}`. Every string translated in the user's language; urls start with `/odoo/` or `/my/`.
- `helpers.HELPERS: dict[str, Helper]` with keys `find_menu`, `my_leave`, `my_todo`, `my_requests`, `open_my_space`.
- `helpers.EXCLUDED = ("his.hr.pay.", "his.hr.medical.visit", "his.hr.document", "his.acad.pay", "account.",
  "mail.message", "hr.employee")` (prefix match on model names).
- `his.mascot.helper`: `name` (the key, unique), `label` (translatable), `active`, `group_ids` Many2many
  `res.groups`. `@api.model _offered(user) -> list[Helper]`: active records whose key is in `HELPERS`, whose groups
  are empty or match the user, and whose helper is `available(env_of_user)`.
- Helper sources and card rules: spec section 5 and its "Calls made after the design review". `find_menu`:
  `env["ir.ui.menu"].load_menus(debug=False)` as the user; match the normalised query tokens (V1 `tools.text`)
  against each menu's full path (`App / Menu / Submenu`); keep menus with an action; best 5 by number of matched
  tokens, then shortest path; url `/odoo/action-<action_id>`. `my_leave` / `my_todo` / My Space part of
  `my_requests`: `env["his.hr.space"].create({})` as the user, read the fields the spec names. To-do lines: the
  activity's `his_hr_kind` and `date_deadline` only. Leave lines: label "Leave", value dates and state label, never
  the leave type. Purchase: `his.purchase.request` with `requester_user_id = uid` and state not in `("done",
  "cancel")`, label = `name`, url `/odoo/action-<his_purchase action id>/<id>` if readable else False. Tickets:
  `helpdesk.ticket` with `partner_id = user.partner_id` and stage not closed, label = `number`, url
  `/my/ticket/<id>`.

- [ ] **Step 1: failing tests `test_helpers.py`:** `test_helpers_offered_by_access` (an employee with an employee
  record and the My Space group gets all five; a user without an employee gets `find_menu`, `open_my_space`,
  and `my_requests` without the My Space part; a helper archived or restricted to another group is not offered);
  `test_find_menu_only_reachable` (a menu restricted to `base.group_system` never appears for an employee; an
  accent-free query finds an accented menu; at most 5); `test_my_requests_only_mine` (another requester's purchase
  request and another contact's ticket never listed; a cancelled one not listed); `test_cards_hide_sensitive`
  (a sick leave line shows "Leave", never the type name; a to-do on a pay sheet with summary `SECRET-SUMMARY` and a
  named record: neither string anywhere in the card; no line value contains a digit amount from a pay model);
  `test_helper_models_not_excluded` (no helper's `models` matches `EXCLUDED`); `test_cards_translated` (titles in
  French for a fr user). Upgrade guard needles: the `his.hr.space` field names used, `requester_user_id` in
  `his_purchase/models/his_purchase_request.py`, `def load_menus(self, debug)` in `base/models/ir_ui_menu.py`,
  `his_hr_kind` in `his_hr_space/models/mail_activity.py` (each only when its module is installed).
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass, lint, commit.

### Task 4: The pipeline's model step, limits and reply controls

**Files:**
- Create: `his_mascot/models/his_mascot_usage.py`, `tests/test_llm_pipeline.py`
- Modify: `models/his_mascot_pipeline.py`, `models/his_mascot_answer.py` (`_match(text, exact=False)`),
  `security/ir.model.access.csv`, `views/menus.xml` (Usage list)

**Interfaces:**
- Consumes: Task 1 `_llm_config`, `_llm_on_for`; Task 2 `build_payload`, `tool_spec`, `complete`, `SENTINEL`;
  Task 3 `his.mascot.helper._offered`, `HELPERS`.
- Produces: `_reply(text)` may also return `{"kind": "card", ...}` (Task 3 shape) or `{"kind": "chat", "text": str}`.
  `his.mascot.answer._match(text, exact=False)`: with `exact=True` a trigger line matches only when
  `tokens(text) == tokens(line)`. `his.mascot.usage` (`user_id` required cascade indexed, `bucket` Datetime = start of
  the UTC hour, `count`), unique `(user_id, bucket)`, `@api.model _reserve(hourly: int, daily: int) -> bool` in its
  own cursor, committed (spec section 6), autovacuum after 90 days. `his.mascot.helper.count` (`helper` Char, `day`
  Date, `count`), unique `(helper, day)`, incremented in the same side transaction, no user. Pipeline
  `_acquire_slot(n: int) -> bool` (advisory locks, spec section 6), `_route(text) -> dict | None`.
- Order in `_reply`: empty or > 500 → fallback; bad word → joke; scripted with `exact=_llm_on_for(env.user)`; if
  `_llm_on_for`: `_route(text)`; else fallback. `_route`: no offered helpers and nothing else → still call (small
  talk); slot, then `_reserve`, then `complete`; a tool reply is validated (name among the offered, arguments match
  the schema: types, `maxLength`, no extra keys) and runs `HELPERS[name].run(env_of_user, **arguments)`; a text reply
  goes through the controls of spec section 7 in order: empty or sentinel, cut at the last sentence end before 600,
  URL or tag (`http`, `www.`, `<`, `](`), V1 word list, any digit (`[0-9٠-٩۰-۹]`). Anything
  failing → `None` → fallback. Exceptions: `_logger.warning(type(exc).__name__)` only.
- System prompt = persona (`answer_persona`, user's language) + "\n" + the fixed rules of Global Constraints.

- [ ] **Step 1: failing tests `test_llm_pipeline.py`** (patch `requests.post`; a helper turns the model on with test
  parameters and puts the test user in a model group; the user has a distinctive name, login and e-mail):
  `test_payload_holds_no_user_or_record_data` (posted JSON equals `build_payload(...)` for the offered tools; the
  serialised request contains none of the user's name, login, e-mail, id, group names, nor a value from any card);
  `test_off_never_calls` (disabled, empty model, user outside the groups); `test_scripted_exact_when_on`
  ("bonjour" → scripted, "bonjour où est ma demande" → model call; with the model off the second is scripted as in
  V1); `test_route_tool_runs_helper` (provider returns `find_menu` → a card); `test_route_validation` (unknown
  name, a helper not offered, extra key, a 500-char argument, arguments not an object → fallback, no helper run);
  `test_reply_controls` (sentinel; `Sorry [[NO_ANSWER]]`; `see https://x`; `<b>x</b>`; a word-list word; `you have
  12 days`; `عندك ١٢ يوم`; `۵ روز`; 5000 characters cut to ≤ 600 at a sentence end; a digit-free reply → `{"kind":
  "chat"}`); `test_user_hourly_limit`, `test_daily_cap`, `test_concurrency_cap` (two cursors from
  `self.registry.cursor()` hold both slots: fallback, no call, no count); `test_nothing_logged` (`assertNoLogs` on
  success; on timeout the only record is the class name, no word of the message); `test_helper_count_no_user`.
  `_reserve` commits in its own cursor: clean its rows in `tearDown`.
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass (V1 tests included), lint, commit.

### Task 5: Client: cards, the chat label, the hint, the banner

**Files:** Modify `static/src/chat/chat_panel.js`, `chat_panel.xml`, `chat_panel.scss`,
`static/src/mascot/mascot_service.js` (`llm` from `session.his_mascot.llm`).

**Interfaces:** Consumes the reply kinds `card` and `chat` of Task 4 and `session_info()["his_mascot"]["llm"]`.

- Card: title, then lines (label, value; a line with `url` is a link), then the card link; all `t-esc` /
  `t-att-href`; an url is used only when it starts with `/odoo/` or `/my/` (same tab), otherwise the line is plain
  text. Chat reply: the text, then under the bubble a small muted label `Chat, not from the ERP`. When `llm` is true:
  the hint under the welcome line and the banner sentence of Global Constraints replace V1's privacy sentence.
- [ ] **Step 1:** implement. **Step 2:** browser checks (`~/sod-fix/ui/serve.sh` + `drv.mjs`), 1440×900 and
  390×844, employee in fr and ar, with a 20-line fake OpenAI-compatible server on the Docker network answering a
  tool call or a text by keyword (record it under the plan's sdd workspace): a card per helper, a chat reply with its
  label, a digit reply → fallback, a 10 s server → fallback at 8 s while a second tab keeps working, model off for a
  user outside the groups (no hint, V1 banner). Console clean. Lint, commit.

### Task 6: Closing

**Files:** Modify `i18n/fr.po`, `i18n/ar.po`, `README.md`, `docs/HANDOFF.md`.

- [ ] **Step 1:** export the terms (the V1 recipe: `odoo i18n export` on the test database, compare with a grep of
  `_t(`, `_lt(`, `env._(` and the data files), complete both catalogues; the language test passes for `his_mascot`.
- [ ] **Step 2:** README gains: the model settings, NVIDIA / vLLM / Ollama examples (base URL, model, empty key
  for Ollama), the "model routes, our code answers" rule in five lines, what is counted and for how long, the
  data-protection warning (typed text goes to the provider), how to add a helper.
- [ ] **Step 3:** lifecycle on a copy of the base: install at `19.0.1.0.0` (a worktree at `main` before this
  branch), upgrade to `19.0.2.0.0` (migration runs: `answer_who` and the tour step rewritten, fr/ar too), uninstall;
  SQL checks of V1's README plus `his_mascot_usage`, `his_mascot_helper%`, `his_mascot_llm_group_rel`, no
  `his_mascot.llm_%` parameter.
- [ ] **Step 4:** full CI replay `~/sod-fix/ci.sh v3 <snapshot worktree>`; then the V1 browser matrix again
  ({employee, admin} × {1440×900, 390×844} × {fr, ar}) plus Settings as admin (key field empty after save) and as
  an employee (no Mascot block).
- [ ] **Step 5:** live check on localhost only, with a key the user types in Settings at that moment (never in a
  file, a command or a log); without one, against the fake server, and say so. Ten real questions (fr, ar, small
  talk, one off-topic), with the candidate models of the spec; report the success rate within 8 s.
- [ ] **Step 6:** commit, HANDOFF paragraph, fresh whole-branch review, then hand over: what was built, the
  ten-minute test steps, what was not checked, the open questions of spec section 12.
