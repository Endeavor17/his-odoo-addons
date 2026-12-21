# HIS Mascot

Oblivious, a small welcome guide for staff: two round buttons in the bottom corner (the mascot, and the PDF guide
above her), a greeting with a short spotlight tour on first login, and a chat that answers by rule (a joke for a
bad word, scripted answers, a polite fallback). The chat route takes one argument, the text, and never logs or
stores it. Backend only: nothing loads in the POS, the website or the portal.

Since V3 (19.0.2.0.0), when an admin switches a language model on for a pilot group, she also answers questions
about the person's own leave, to-dos and requests, finds screens, and chats briefly (see "Language model" below).
The model is off by default.

## Install

- Local: `odoo -d <db> -i his_mascot` (repo mounted as an addons path).
- Staging: `odoo-upgrade his_mascot --install` on the VPS (new modules are not installed by the image's auto `-u`).

## Configure (Settings, admin)

- **Settings > General Settings > Mascot**: upload the guide PDF (the Guide button stays hidden until one exists)
  and edit the sentence she says when she has no answer (translate it with the language button).
- **Settings > Mascot > Answers**: scripted answers, one trigger per line (accents and capitals ignored, whole words
  only), optional link (`/...` or `https://...`) or tour stop ("Show me").
- **Settings > Mascot > Tour stops**: title, text, CSS selector, side, "open the app menu first", groups. A stop
  whose target is absent or hidden for the user is skipped.
- **Settings > Mascot > Word list**: French, Arabic, Darija (Arabic script and Arabizi). The seeded Darija entries
  need a native speaker's review.
- Each user can minimise or hide her; the user menu entry "Show Oblivious" brings her back.

## Language model (V3)

**The rule: the model routes, our code answers.**
1. The model receives only what the person typed, plus the names and descriptions of the helpers this person may use.
2. It answers with one helper name (and, for `find_menu`, a few keywords) or a short text.
3. Odoo checks the name and the arguments, then runs the helper **as the person**, with their own rights.
4. The helper's card (their leave, requests, to-dos, screens) is shown to the person and never sent to the model.
5. A text reply is refused if it holds a link, a tag, a listed word or any digit, and is labelled
   "Chat, not from the ERP".

**Settings > General Settings > Mascot > Language model** (system admins only): switch, endpoint, API key
(write-only: the form never shows it back; "Remove key" deletes it), who may use it (empty = nobody), deadline
(8 s), reply length, limits (20 messages per person per hour, 500 per day for everyone, 2 calls at the same time),
the persona text, the **Models** list and the **Helpers** list (switch one off or keep it for some groups).

**Models: a short ordered list, with automatic switching** (spec `docs/superpowers/specs/2026-12-19-his-mascot-model-list-design.md`).
Only listed models ever receive a message; an empty list turns the model off. Default list: `qwen/qwen4-35b-a3b`,
then `minimaxai/minimax-m3.1-flash` (on 2026-12-19 NVIDIA's free MiniMax stopped answering while Qwen 4 answered in
1-5 s). Each question uses the first model not marked down:
- no reply in time, "overloaded" (5xx) or a refused request: that model is skipped **15 minutes**, and the same
  question tries the next model (two at most; budget = deadline + 4 s, a second try needs 2 s left; a short second
  try that runs out of time marks nothing);
- too many requests (429), key refused (401/403) or provider unreachable: **every** model is skipped **1 minute**,
  no second try (the next model would fail the same way);
- every model down: the scripted answers, then the fallback, at once, with no call and no limit spent;
- an hourly task reads the provider's `/models` and skips listed models it no longer offers (nothing changes if the
  list cannot be read, so a provider without `/models` is never punished);
- the Models list shows "Working", "Down since 19/12 10:42: No reply in time", "Retrying (...)" or "Not in the
  provider's list"; saving a new key, endpoint or switch clears every mark, and renaming a row clears its own.
Marks hold a model name, times and a reason code: no text, no person (written without `write_uid`). The log line is
`Mascot model [<names>] marked down: <reason>`.

| Provider | Endpoint | Model (example) | Key |
|---|---|---|---|
| NVIDIA hosted (default) | `https://integrate.api.nvidia.com/v1` | `qwen/qwen4-35b-a3b`, `minimaxai/minimax-m3.1-flash` (default list) | NVIDIA API key |
| vLLM (self-hosted) | `http://<host>:8000/v1` | the served model name | empty, or the server's key |
| Ollama (self-hosted) | `http://<host>:11434/v1` | `llama3.1` | empty |

**Data protection.** What the person types leaves for the provider. With NVIDIA's hosted endpoint it leaves the
country (Algerian law 18-07): decide before real users are in the pilot group, or use a self-hosted endpoint. No
ERP record, no name, login, e-mail or group of the person is ever sent.

**What is counted, and for how long.** `his.mascot.usage`: per person and hour, how many messages went to the model
(for the limits). `his.mascot.helper.count`: per helper and day, how many times it answered, with nobody named. No
text is stored anywhere. Both are purged after 90 days (Settings > Mascot > Model use / Helper use). Logs carry an
exception class name at most.

**Adding a helper.** Write a class in `helpers/` (see `helpers/base.py`: `name`, an English `description` for the
model, `parameters` as a JSON schema of short strings with `additionalProperties: false`, `models` it reads,
`run(env, **arguments)` returning a card built with `card()` and `line()`). Register it in `helpers/__init__.py`,
add a `his.mascot.helper` record in `data/his_mascot_helper_data.xml`, and a test that runs it as a user without the
right and as another user. Rules: never sudo on the data path, never take a person or a record id, never show pay,
HR documents, accounting, medical details or free text from a record; links start with `/odoo/` or `/my/`.

## Character

`static/src/img/mascot/` (five SVG files, see its README) and `static/src/mascot/ring.scss`. Validated on
2026-12-18; design notes in `docs/superpowers/specs/2026-12-18-his-mascot-*`. Tour engine: driver.js, vendored in
`static/lib/driverjs/` (see `VENDOR.md`), fetched only when a tour starts.

## Rollback

Uninstall from Apps (or `env['ir.module.module'].search([('name', '=', 'his_mascot')]).button_immediate_uninstall()`
in `odoo shell`). It removes its tables (including `his_mascot_llm_group_rel`), the `his_mascot_*` columns on
`res_users_settings` and `res_company`, the guide attachment, the `his_mascot.*` system parameters (uninstall hook) and every record it created. Checked
on a copy of the local base on 2026-12-18:

```sql
SELECT count(*) FROM ir_model_data WHERE module = 'his_mascot';                                  -- 0
SELECT count(*) FROM ir_config_parameter WHERE key LIKE 'his_mascot.%';                          -- 0
SELECT count(*) FROM information_schema.columns
 WHERE table_name IN ('res_users_settings', 'res_company') AND column_name LIKE 'his_mascot_%';  -- 0
SELECT count(*) FROM information_schema.tables WHERE table_name LIKE 'his_mascot_%';             -- 0
```

V3 checks (lifecycle 19.0.1.0.0 -> 19.0.2.0.0 -> uninstall, see the HANDOFF of the V3 pull request): the same
queries, which also cover `his_mascot_usage`, `his_mascot_helper%`, `his_mascot_llm_group_rel` and the
`his_mascot.llm_%` parameters.

Odoo's chat bubbles go back to their usual place as soon as the module is gone (it only set a CSS variable).
