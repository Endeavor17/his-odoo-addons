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
  `qwen/qwen4-35b-a3b`, unique, stripped), `active`, `down_until` (Datetime), `down_since` (Datetime), `down_reason`
  (selection: `timeout` "No reply in time", `overloaded` "Overloaded", `rate_limited` "Too many requests",
  `refused` "Refused the request", `missing` "Not in the provider's list"), `missing` (Boolean, set by the hourly
  check), and a computed `status` text for the list ("Working", "Down since 10:42: No reply in time", "Not in the
  provider's list").
- Settings: the "Model" field is replaced by a "Models" button (same style as "Helpers") opening an editable list
  (handle, name, status, active). The setting help says the first working model on the list is used.
- Default list (data, noupdate): `qwen/qwen4-35b-a3b`, `minimaxai/minimax-m3.1-flash` in that order. `DEFAULT_MODEL`
  goes away.
- Migration (19.0.2.1.0, post-migrate): if `his_mascot.llm_model` is set and not already listed, insert it FIRST; then
  delete that parameter. Staging (param = Qwen 4) ends with Qwen 4, MiniMax.
- `_llm_config()` returns `None` when the switch is off, the URL is bad, or the list is EMPTY (no active row). It no
  longer carries one model; the pipeline asks for the usable models at call time.

### Calling with switching

- `llm.complete()` reports why it failed: it returns `(result, failure)` where `failure` is `None` on a 200 answer
  (even an unparseable or empty one: the model is alive) or one of the reason codes: connect error / read timeout /
  past the deadline / body over the cap -> `timeout`; 429 -> `rate_limited`; 5xx -> `overloaded`; any other non-200
  (4xx, 3xx) -> `refused`. Still never raises, never logs.
- `_route(text)`: one concurrency slot and ONE usage reservation per question (limits count questions, not attempts).
  Usable models = active, not `missing`, `down_until` empty or past, in list order. None usable -> `None` at once (no
  HTTP call). Budget for the question = `timeout + 4` s (12 s by default). Attempt 1 gets `min(timeout, budget left)`;
  if it fails, attempt 2 (the next usable model) runs only if at least 2 s of budget are left, with what is left. A
  third model is never tried in the same question.
- A failed attempt marks the model down: `down_until = now + 15 min`, `down_since` kept if already set else now,
  `down_reason`, written in its own committed cursor (like `_reserve`), as SQL on the row, so it sticks even if the
  request rolls back and needs no admin rights. A successful attempt clears `down_until`, `down_since`, `down_reason`
  the same way (only if they were set, to avoid a write per question).
- One `_logger.info` line per marking: model name and reason code. Never the text, never the reply.
- Everything after the reply (helper run, reply controls, V1 fallback) is unchanged from V3.

### Hourly check of the provider's list

- `llm.list_models(base_url, api_key, timeout)`: GET `<base>/models` (with the key if one is set, no redirects, body
  cap), returns the set of ids, or `None` on any failure or unexpected shape.
- An `ir.cron` every hour, active, runs `_cron_check_models`: does nothing if the switch is off or `list_models`
  returns `None` (a provider without `/models` is never punished); otherwise sets `missing` on each listed model
  absent from the set and clears it on the others.

### Privacy and access

- New rows hold model ids and times only. ACL: system only, full rights. No record rule needed.
- The hourly check sends nothing but the key header to the provider.

## Tests (the builder writes them first)

- `llm.complete` failure codes: timeout, connect error, 429, 503, 401, 200 empty -> `(None, None)`.
- `llm.list_models`: good list, non-200, bad JSON, wrong shape, oversize.
- Pipeline: first model fails -> second answers, first marked down (committed, visible from another cursor); a down
  model is skipped with no HTTP call; after 15 minutes it is tried again; success clears the mark; a second attempt is
  skipped when under 2 s of budget is left; never a third attempt; every model down -> V1 answer with no HTTP call;
  one usage reservation per question even with two attempts.
- Cron: marks missing / clears missing; does nothing when the list call fails or the switch is off.
- Migration: param inserted first and deleted; already-listed param not duplicated.
- Access: an employee cannot read the model list (and the his_access_base policy test still passes).

## Left to the builder

- Exact view layout, French and Arabic wording.
- Whether the status text is a computed Char or built in the view.
