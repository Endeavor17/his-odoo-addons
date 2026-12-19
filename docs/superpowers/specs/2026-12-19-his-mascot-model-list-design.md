# his_mascot: a short list of models with automatic switching (design)

Date: 2026-12-19. Approved by the user in conversation the same day ("yes, a short list in settings, run with it").
Builds on V3 (`docs/superpowers/specs/2026-12-18-his-mascot-v3-design.md`), whose rules all still hold.

## Why

On 2026-12-19 the user turned the model on on staging and got only the fallback answer. NVIDIA's free MiniMax M3.1
Flash (the configured model) gave no reply at all in 25-30 s, while Qwen 4 answered the same key in under a second.
The day before, MiniMax answered in about 2 s. Free models come and go. Today one dead model means a dead mascot
until an admin edits Settings. The mascot must notice a dead model and use another one on its own.

## Goals

- An admin keeps a short, ordered list of models in Settings. Only listed models ever receive a staff message.
- Each question uses the first listed model that is not marked down.
- A model that fails is marked down for 15 minutes and skipped; the same question tries the next model, at most two
  models per question, so the worst wait stays near 12 s (default settings).
- About once an hour the mascot reads the provider's public model list and skips listed models that have disappeared
  from it.
- Settings shows, per model, "Working" or "Down since <time>" with the reason, so an admin sees what is happening.
- Every model down: today's behaviour (V1 scripted answers, then the fallback), with no wait.

## Non-goals

- Picking models automatically from the provider's whole list (rejected by the user: unknown models, some cannot pick a
  helper, staff messages would reach models nobody approved).
- Several providers or several keys: one endpoint, one key, as in V3.
- A "try again now" button on a down model (it comes back alone after 15 minutes; an admin can also delete and re-add
  it). Call: skipped as not asked for.
- Measuring answer quality per model. A model that answers 200 is "working", even if its answer is refused by the reply
  controls.

## Anti-goals

- Any staff text, card or record data in the stored status, the log or the hourly check. The status holds a model name,
  a time and a fixed reason code only.
- A question that waits through several dead models (the 15-minute memory exists to avoid it).

## Constraints (from V3, unchanged)

- `tools/llm.py` imports only json, time, requests; no new Python package.
- Model, status and the list are admin-only (`base.group_system`); the access-policy test refuses `base.group_user` ACLs.
- The key is never typed, stored or printed anywhere but the Settings field.
- English source strings, complete fr.po and ar.po.

## Approaches considered

1. **A comma-separated Char field in place of "Model", status in config parameters.** Smallest diff, but a status per
   model in parameters is awkward to show and to order. Rejected.
2. **A small admin-only model `his.mascot.llm.model` (one row per model: order, name, status), edited in a list reached
   from Settings, like the existing Helpers list.** Status is a column; drag to reorder; the failure write is one SQL
   UPDATE. **Picked.**
3. **Automatic choice from NVIDIA's whole list.** Rejected by the user (see Non-goals).

## Design

### The list

- New model `his.mascot.llm.model`: `sequence` (handle), `name` (the provider's model id, e.g.
  `qwen/qwen4-35b-a3b`, unique, stripped), `down_until` (Datetime), `down_since` (Datetime), `down_reason`
  (selection: `timeout` "No reply in time", `overloaded` "Overloaded", `refused` "Refused the request",
  `rate_limited` "Too many requests", `key_refused` "Key refused", `unreachable` "Provider unreachable"),
  `missing` (Boolean, set by the hourly check), and a computed `status` text: "Working"; "Down since 19/12 10:42: No
  reply in time" while `down_until` is in the future; "Retrying (failed since 19/12 10:42: No reply in time)" once
  `down_until` has passed but no answer has cleared it; "Not in the provider's list" when `missing`.
  No `active` field (review: archived row + unique name = a confusing duplicate error): removing a model = deleting
  its row.
- Settings: the "Model" field is replaced by a "Models" button (same style as "Helpers") opening an editable list
  (handle, name, status, active). The setting help says the first working model on the list is used.
- Default list (data, noupdate): `qwen/qwen4-35b-a3b`, `minimaxai/minimax-m3.1-flash` in that order. `DEFAULT_MODEL`
  goes away.
- Migration (19.0.2.1.0, post-migrate): if `his_mascot.llm_model` is set and not already listed, insert it FIRST
  (sequence below the defaults); then delete that parameter. Param absent, or equal to a listed default: the default
  order stands (call, review question 2: Qwen first, as in the approved list). Staging (param = Qwen 4) ends with
  Qwen 4, MiniMax.
- `_llm_config()` returns `None` when the switch is off, the URL is bad, or the list is EMPTY (no row). It no
  longer carries one model; the pipeline asks for the usable models at call time. The list is read with `sudo()`
  (`_llm_config` runs for every internal user on each page load, `ir_http.py`) and never through an ormcache: marks
  are written by raw SQL in another cursor, which does not signal other workers.

### Calling with switching

- `llm.complete()` reports why it failed: it returns `(result, failure)` where `failure` is `None` on a 200 answer
  whose body was read whole (even unparseable or empty: the model is alive), else a reason code:
  - model-level: read timeout, past the deadline, body over the cap or a broken body on a 200 -> `timeout`;
    5xx -> `overloaded`; 400/404/422 and other non-200 not listed below -> `refused`;
  - provider-level: 429 -> `rate_limited`; 401/403 -> `key_refused`; connect error, DNS error, TLS error ->
    `unreachable`.
  Still never raises, never logs.
- `_route(text)` order: (1) config; (2) usable models = not `missing`, `down_until` empty or past, list order; none
  -> `None` at once, BEFORE any slot or reservation, so an outage spends nobody's limits; (3) one concurrency slot and
  ONE usage reservation per question (limits count questions, not attempts); (4) attempts.
- Time: budget = `timeout + 4` s (12 s by default). Each attempt gets `min(timeout, budget left)`. Attempt 2 runs
  only if attempt 1 failed with a MODEL-level reason and at least 2 s of budget are left. A third model is never tried.
  The 12 s is the typical worst case: `complete` checks its deadline between body bytes only, so headers and one
  stalled byte can each add a read timeout (the V3 `shortcut:` in `llm.py` stands; about 20 s in the very worst case,
  documented, not fixed here).
- Marking after a failed attempt:
  - model-level reason: `down_until = now + 15 min`; provider-level reason: `down_until = now + 1 min` on EVERY listed
    model (call, review question 1: the next model would fail the same way; a blip costs one minute, not fifteen).
  - a `timeout` on an attempt given less than `timeout` seconds does NOT mark (a short second attempt must not mark a
    healthy model).
  - `down_since` kept if already set, else now; `down_reason` set.
  - written in its own committed cursor (like `_reserve`) as SQL `UPDATE ... WHERE id IN (SELECT id ... FOR UPDATE
    SKIP LOCKED)`: a row locked by an admin save, the cron or a test is skipped, never waited on (a missed mark is
    harmless). Never sets `write_uid`/`write_date` (they would record who asked and when).
  - A successful attempt clears `down_until`, `down_since`, `down_reason` the same way, only if they were set.
- One `_logger.info` line per marking: model name(s) and reason code. Never the text, never the reply.
- Settings `set_values` clears every mark and `missing` when the key, the endpoint or the switch changes; renaming a
  row clears its own marks (an admin who fixes the key must not keep seeing "Down").
- Everything after the reply (helper run, reply controls, V1 fallback) is unchanged from V3.

### Hourly check of the provider's list

- `llm.list_models(base_url, api_key, timeout)`: GET `<base>/models` (with the key if one is set, no redirects, its
  own body cap of 2 MiB), returns the set of ids, or `None` on any failure, unexpected shape or an EMPTY list.
- An `ir.cron` every hour, active, runs `_cron_check_models`: does nothing if the switch is off or `list_models`
  returns `None` (a provider without `/models` is never punished); otherwise sets `missing` on each listed model
  absent from the set and clears it on the others.

### Privacy and access

- New rows hold model ids and times only. ACL: system only, full rights. No record rule needed. Uninstall drops the
  table and the cron; `hooks.py` already removes the `his_mascot.llm_` parameters.
- The hourly check sends nothing but the key header to the provider.

## Tests (the builder writes them first)

- `llm.complete` failure codes: read timeout, connect error, 429, 503, 401, 403, 404, oversize 200, 200 empty ->
  `(None, None)`.
- `llm.list_models`: good list, non-200, bad JSON, wrong shape, empty list, over 2 MiB.
- Pipeline: first model times out -> second answers, first marked down 15 min (committed, visible from another
  cursor); a down model is skipped with no HTTP call; after 15 minutes it is tried again; success clears the mark; a
  second attempt is skipped when under 2 s of budget is left; never a third attempt; a short attempt's timeout does
  not mark; 401 on the first model -> no second attempt, every model down 1 minute; every model down -> V1 answer with
  no HTTP call, no slot and no reservation; one reservation per question even with two attempts; a row locked by
  another transaction does not block the request; `write_uid` untouched; the log line is exactly name + reason; an
  employee's question reads the list (sudo).
- Cron: marks missing / clears missing; does nothing when the list call fails, returns an empty list, or the switch
  is off.
- Settings: changing the key clears marks and `missing`.
- Migration: param inserted first and deleted; param equal to a listed default not duplicated, default order kept;
  param absent.
- Access: an employee cannot read the model list (and the his_access_base policy test still passes).
- Existing tests to adapt: `test_llm_pipeline.py` (a 429 called once; `assertNoLogs` on a timeout, which now logs),
  `tests/common.py` (the `model` param), `test_llm_settings.py` (model field and default), `test_llm_client.py`
  (`complete` now returns a pair). Tests that commit marks need a tearDown like `test_llm_pipeline.py`'s.

## Left to the builder

- Exact view layout, French and Arabic wording.
- Whether the status text is a computed Char or built in the view.

## Review (Fable 5.2, high, 2026-12-19)

One Critical (a provider-wide failure marked every model down for 15 minutes) and six Important points, all folded in
above: usable check before slot and reservation, `min(timeout, left)` for both attempts and the honest worst case, a
short attempt does not mark, the four rules of the mark write, marks cleared on a settings change, empty `/models`
list ignored with its own body cap. Minors folded in: status after expiry, `missing` kept once, `active` dropped,
oversize body on a 200 = failure, migration cases, tests to adapt. The two owner questions were settled as calls
(provider-level failures: 1 minute, no second try; Qwen first after the upgrade).
