# his_mascot V3: Zellij helps with the ERP (design)

Date: 2026-12-18. Status: **reviewed by Fable 5.2 (high effort) on 2026-12-18; review findings applied; waiting for the user's
approval**.
Builds on V1, which is merged and on staging (PR #164, spec `2026-12-18-his-mascot-design.md`). That spec's
section 10 (PR #166) records the user's decisions behind this document.

## 1. Intent

A member of staff stuck in the ERP asks Zellij in their own words ("combien de jours de congé il me reste ?", "où je
fais une demande d'achat ?", "où en est ma demande ?"). She answers with **their** data or the right screen, in one
step, and never shows what they could not open themselves. She is a guide to the ERP, not a second ERP: she reads,
points and links; she does not act.

**Why now:** V1 greets and tours, but every real question ends on the fallback sentence. The user skipped V2 (a
general chatbot) because answering ERP questions is what staff need.

## 2. Decisions already taken by the user (2026-12-18)

- V2 (LLM small talk only) is **skipped**; V3 goes straight to ERP help.
- The model is called with **plain `requests` inside Odoo** (OpenAI-compatible `/chat/completions` with the standard
  `tools` field). No agent framework, no new Python package, no new container. The OpenAI Agents SDK was chosen
  then dropped: in the Odoo image it adds 33 packages and replaces four Odoo libraries (urllib3, certifi, idna,
  typing_extensions), and uploads traces to OpenAI by default.
- Provider for development: NVIDIA's hosted endpoint (`https://integrate.api.nvidia.com/v1`); model chosen in
  Settings (first candidates to test: Kimi K3, then DeepSeek V4 Pro). Any OpenAI-compatible endpoint works by
  changing three settings.
- Design reviewed by Fable 5.2 on high effort.

The V1 brief's hard rules still hold (Appendix A of the V1 spec), with one change the user made: Zellij may now
**help with ERP data**, but the model itself still never receives it (section 4).

## 3. Goals, non-goals, anti-goals

**Goals**
- Five read-only helpers (section 5), each answering as the logged-in user, with a link to the real screen.
- Small talk answered by the model when no helper fits, under the same reply controls.
- An admin can switch the model off, restrict it to groups (pilot department first), switch each helper off or
  restrict it to groups, and change provider without code.
- Fallback to V1 behaviour on any failure: timeout, limit, provider down, unknown answer.

**Non-goals (V3)**
- Writing anything: no leave request created, no purchase request submitted, no message sent. (A later phase may
  pre-fill a form that the person submits; not designed here.)
- Questions about other people (a colleague's leave, who earns what, someone's phone).
- Pay, medical leave, HR files, accounting, teacher pay: not even through a helper. Zellij gives a link to the
  screen at most.
- Memory across messages: each message is answered alone, as in V1.
- POS, website, portal: still absent (backend bundle only).

**Anti-goals (a failure even if it works)**
- A record's content reaching the provider (NVIDIA is abroad: Algerian law 18-07).
- A user seeing through Zellij anything they could not open in the ERP.
- A slow provider tying up Odoo workers (staging has 4).
- An API key in Git, a log, or anything sent to the browser.
- A typed message written to a log, a table, or a notification.

## 4. The core rule: the model routes, our code answers

```
message ─► V1 steps (length, bad word; scripted answers as in 4.1)   ── answered here when they match
        ─► model call: the text + the helpers THIS user may use (names, descriptions, parameter shapes)
               │  NO record data, NO user name / login / e-mail / id / groups
               ▼
           the model returns ONE of:
             a) a helper call  {name, arguments}   ─► Odoo validates the name and the arguments,
                                                       runs the helper with the user's own rights (no sudo
                                                       beyond what the helper's source already does),
                                                       renders a card. The card is NEVER sent back to the model.
             b) a short text reply                  ─► reply checks (section 7) ─► shown as text
             c) "[[NO_ANSWER]]", anything else, an error, a timeout ─► the V1 fallback
```

### 4.1 Scripted answers when the model is on (my call, after the design review)

V1's seeded triggers match anywhere in a message (`conge`, `bonjour`, `merci`, `aide`, `tour`...), so "combien de
jours de congé il me reste ?" would get the scripted "Leave requests are made in My Space" and never reach
`my_leave`. When the model is on for the user, a scripted answer wins only when the message, once normalised, **is**
one of its trigger lines (exact token sequence, nothing else). When the model is off, V1's "anywhere" matching stays.
No data migration needed; the order test of section 11 tests both modes.

Consequences:
- What leaves the country is only what the person typed, and the helper names/descriptions (our own text).
- Text planted in a record can never instruct the model: the model never reads records.
- A tricked model can at most pick a helper the person is already allowed to use, with arguments we validate; the
  helper then shows only what the person may see.
- One model call per message: no loop, so the 8 s deadline is the whole cost.

## 5. The first helpers (my call; the user did not list questions, see section 12 question 1)

Each helper is a small Python class in `his_mascot/helpers/`, registered in a dict. It declares:
`name` (stable, English), `description` (English, sent to the model), `parameters` (JSON schema, strings only,
max lengths), `models_needed` (offered only when those models exist in the registry, so `his_mascot` depends on no
HR or purchase module), and `run(env, **args) -> card`. `run` receives the **user's** environment.

| Helper | Answers | Source (read as the user) | Card |
|---|---|---|---|
| `find_menu(query)` | "where do I…", "how do I find…" | The menus the user can open: `ir.ui.menu.load_menus(debug=False)` as the user, matched on the menu's full path in the user's language with the V1 normaliser; best 5 | Up to 5 links (path + open) |
| `my_leave()` | "how many days left", "my leave" | `his.hr.space` (My Space), computed for the logged-in user: annual days available, allocated, requests pending | 3 lines + link to My Space |
| `my_todo()` | "what do I have to do", "my tasks" | `his.hr.space`: HR to-dos and the open questionnaire | Count + up to 5 lines (kind label and deadline only) + link |
| `my_requests()` | "where is my request", "my requests" | `his.hr.space` (leave, training needs, mobility) + `his.purchase.request` where `requester_user_id = me`, not done or `cancel` + `helpdesk.ticket` whose contact is my partner, not in a closed stage | Up to 8 lines (kind, reference or dates, status) + links |
| `open_my_space()` | "my space", "my documents" | none | One link |

Rules for every helper:
- **No sudo on the data path**: the helper calls the same model methods a user's screen would. Where the source
  already uses sudo internally (My Space reads the QVP answer with sudo), that is the source's existing contract;
  the helper adds none.
- **Only "me"**: no helper takes a person, an employee, a partner or a record id as a parameter. `find_menu` takes
  free text; the others take nothing.
- **Fields allowlist**: a card carries labels, short values, states and links only. No amounts, no free text from
  a record (descriptions, notes, messages), so nothing planted in a record can reach the screen as instructions
  either.
- **Excluded areas**: no helper over pay (`his.hr.pay.*`), medical leave details, HR documents, accounting, teacher
  pay, Discuss messages. A test lists the models each helper reads and fails if one of these appears.
- Every helper returns a translated card (the user's language) and never raises to the client: an error becomes
  the fallback, logged as the exception class name only.

Calls made after the design review (mine):
- **To-do lines** show the kind label (from My Space's own list) and the deadline only: never the activity's
  `summary` or the record name, which can name a colleague. The excluded-areas test checks each to-do's
  `res_model`, not only the helper's model.
- **Medical leave**: every leave line shows a generic "Leave" with its dates and status, never the leave type; the
  balance is the annual leave only (as My Space). Sick leave, work accident, maternity and medical visit are thereby
  never named.
- **"Reference"**: purchase request `name`, ticket `number`; leave, training need and mobility show their dates
  (the training need's `name` is free text: not shown).
- **Excluded models** (the test list): `his.hr.pay.*`, `his.hr.medical.visit`, `his.hr.document`, `his.acad.*` pay
  lines, `account.*`, `mail.message`, `hr.employee` (private fields).
- **Helpdesk links**: staff follow tickets on the portal page `/my/ticket/<id>`, not in the backend. Helper links
  are built by our code, never by the model, and may be `/odoo/...` or `/my/...`; the client allows exactly these
  two prefixes.
- A helper is offered only when the user has read access to its models (`check_access` with
  `raise_exception=False`), not merely when the models exist. Only the first tool call of a reply is used.

Also fixed with V3: the V1 tour stop "My Space" says "leave, payslips, documents and requests"; My Space shows no
payslips. The text becomes "leave, to-dos and requests".

## 6. The model call

- `tools/llm.py` keeps the V2 plan's shape (imports only `json`, `time`, `requests`; a test parses its imports):
  `build_payload(system_prompt, user_text, model, max_tokens, tools)` and `complete(base_url, api_key, payload,
  timeout) -> dict | None` returning either `{"tool": name, "arguments": dict}` or `{"text": str}`.
- Payload, exactly: `model`, `messages` = [system, user], `tools` (the user's allowed helpers, OpenAI function
  format), `tool_choice: "auto"`, `max_tokens`, `temperature: 0.3`, `stream: false`. Nothing else: no `user`
  field, no history, no metadata.
- The system prompt = the admin's persona text (Settings, translatable default) + fixed rules appended in code that
  an admin cannot remove: reply in the user's language; at most three sentences; never invent ERP facts, use a
  tool or say `[[NO_ANSWER]]`; no links.
- Transport, from the V2 plan: connect timeout 3 s, total deadline 8 s measured with `time.monotonic()` over a
  streamed read, body cap 64 KB, `allow_redirects=False`, `Authorization` only when a key is set. Never raises,
  never logs.
- Concurrency cap across workers: `pg_try_advisory_xact_lock(KEY, slot)` for slots 1..N (default 2) on the request
  cursor; no slot = fallback at once (V1 spec 4.3 A).
- Rate limits: per user per hour (default 20) and per day in total (default 500), reserved **before** the call in
  its own short transaction (`INSERT … ON CONFLICT … WHERE count < limit`), counters purged after 90 days.

## 7. Reply controls (for the text replies, b in section 4)

Applied in order; any failure gives the fallback:
1. Empty, or the sentinel `[[NO_ANSWER]]` anywhere: fallback.
2. Longer than 600 characters: cut at the last sentence end before 600.
3. Contains a URL or a markup-looking tag (`http`, `www.`, `<`, `](`): fallback. Links only come from helper cards.
4. Contains a word of the V1 word list: fallback.
5. **Contains any digit** (Western `0-9`, Arabic-Indic `٠-٩`, Eastern Arabic-Indic `۰-۹`): fallback. Decided by the
   user on 2026-12-18 (design review question): a figure can only come from a helper card, so the model can never
   state "you have 12 days left" or "your request no. 42 was approved" in Zellij's voice. Enforced in code, not in the
   prompt.
6. Rendered with `t-esc`, as every V1 text, **with a visible label** under the bubble: "Chat, not from the ERP"
   (translated), so a small-talk reply is never mistaken for an ERP answer. Cards and scripted answers carry no
   label.

Helper calls: the name must be one of the helpers offered to this user in this call; arguments must match the
schema (types, max length 100, no extra keys). Otherwise fallback.

## 8. Settings and records

- Parameters (`his_mascot.` prefix, system only; removed by the V1 uninstall hook): `llm_enabled` (off),
  `llm_base_url` (NVIDIA default), `llm_api_key` (write-only: the form never shows it back; a "key stored" label
  and a "Remove key" button), `llm_model` (empty = off), `llm_timeout` (8), `llm_max_tokens` (300),
  `llm_user_hourly_limit` (20), `llm_daily_cap` (500), `llm_max_concurrent` (2).
- `res.company` (or a parameter) `his_mascot_llm_group_ids`: who may use the model. Empty = nobody, so turning the
  model on needs a group chosen: the pilot department first.
- `his.mascot.helper` records, one per helper (seeded, `noupdate`): `active`, `group_ids` (empty = everyone who may
  use the model). Admin list under Settings > Mascot > Helpers.
- Persona text: a translatable record (like the V1 fallback), edited from Settings.
- Counters: `his.mascot.usage` (user, hour, count) for limits; `his.mascot.helper.count` (helper, day, count) for
  "which helpers are used", no user. No content anywhere.
- `session_info()["his_mascot"]["llm"]`: true only when on, fully configured and the user is in a model group. The
  panel then shows a hint ("Ask me about your leave, your requests, or where to find a screen").

## 9. Client

- Chat panel: a reply of kind `card` renders a small block (title, label/value lines, links) with `t-esc` and
  `t-att-href`; internal links only (`/odoo/...`), opened in the same tab. Typing dots while waiting (up to 8 s).
- Two V1 texts become false and change (my call; new fr/ar translations; `answer_who` is `noupdate`, so a
  migration script rewrites the seeded record if it was not edited):
  - privacy banner: "Do not type personal or professional details: what you write goes to an external service."
    (shown only when the model is on for the user; otherwise V1's sentence stays);
  - `answer_who`: "I am Zellij, the welcome guide of the HIS portal. I can show you your own leave, requests and
    to-dos, and only what you can already open."

Accepted after the design review (no change): the API key, as an `ir.config_parameter`, is visible to system admins
under Technical > System Parameters and in database dumps ("admin only" in the brief). The tool list a user is
offered reflects their access coarsely; with five helpers this is accepted. If the chosen model reasons before
answering and misses the 8 s deadline, the live check reports it and a setting for extra request fields is a
separate decision.

## 10. Approaches considered

- A. OpenAI Agents SDK in a separate container (strong isolation, one more service to run). Kept for a future
  multi-step phase.
- B. **Plain `requests` inside Odoo, the model routes and never reads data. Chosen by the user.**
- C. OpenAI Agents SDK inside the Odoo image. Rejected: replaces four of Odoo's libraries.
- (Considered and rejected earlier: smolagents, multi-agent frameworks, memory servers, separate chat platforms,
  existing Odoo AI addons, which all send record data to the model.)

## 11. Tests (each seen failing first)

- Payload: for a message, the JSON sent equals `build_payload(...)` exactly; the serialised request (URL, headers,
  body) holds none of the user's name, login, e-mail, id, group names, nor any value of any card.
- `tools/llm.py` imports only `json`, `time`, `requests`.
- Order: a bad word or a scripted trigger never calls the provider.
- Each helper: run as an employee without the relevant right returns no foreign record; run as a user in another
  department sees only their own; `my_requests` never lists another requester's purchase request or another
  contact's ticket; `find_menu` never returns a menu the user cannot open (a menu restricted to `base.group_system`
  is absent for an employee).
- Excluded models: introspect each helper's models list; none of the excluded models appears.
- Validation: unknown helper name, a helper not offered to this user, extra argument, a 500-character argument:
  fallback, no helper run.
- Reply controls: sentinel, URL, tag, bad word, 5000 characters, a digit in each of the three digit sets (and a
  digit-free reply passes, labelled).
- Transport (from the V2 plan): timeout, connection error, 401/429/500, garbage JSON, a drip feed past the deadline
  (returns in under 1.5 s at timeout 0.5), body over 64 KB.
- Limits: hourly per user, daily cap, concurrency (two held slots: fallback, no call, no count).
- Nothing logged: `assertNoLogs` on success; on failure only the exception class name.
- Settings: the key never comes back (default_get, read, session_info); saving with an empty field keeps it;
  "Remove key" removes it; a non-admin cannot read the parameters; `ftp://` refused as base URL.
- Groups: model off for users outside the model groups (no call, hint hidden); helper restricted to a group is not
  offered outside it.
- Browser: the V1 matrix again, plus a card in fr and ar, a model timeout (fallback after 8 s while a second tab
  keeps working), the Settings screen as admin (key field empty after save) and as an employee (no Mascot block).
- Live check on localhost with a key the user types in Settings at that moment (never in a file or a command).

## 12. Open questions (defaults applied unless the user says otherwise)

1. **Which questions do new staff really ask?** Default: the five helpers of section 5. The user's real list would
   replace or extend it; each helper is small.
2. ~~Small talk through the model~~: **decided 2026-12-18**: kept, with digits refused and a visible "Chat, not from
   the ERP" label (section 7).
3. **Pilot group** for the first weeks: default "nobody until an admin picks a group".
4. **Data leaving the country**: only typed text goes to NVIDIA; still the user's decision before real users.
   A self-hosted endpoint needs three settings changed.
5. **Darija routing quality**: the model may route Arabizi poorly; measured in the live check, not designed for.

## 13. Risks

- Routing quality: the model picks the wrong helper or none. Mitigation: clear helper descriptions, the scripted
  answers still run first, a helper card always shows what it answers so a wrong one is obvious.
- Provider limits and latency on NVIDIA's free endpoints: the 8 s deadline and the fallback cover it; the
  measured success rate decides the model.
- My Space changes: helpers depend on `his.hr.space` field names; an upgrade guard test lists them (like V1's).
- The user's helper list may differ from mine (question 1).
