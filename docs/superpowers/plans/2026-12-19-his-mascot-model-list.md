# his_mascot model list with automatic switching — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the single "Model" setting with a short ordered admin list; each question uses the first model not
marked down, a failing model is skipped for a while, and an hourly check skips models the provider no longer lists.

**Architecture:** `tools/llm.py` reports why a call failed and can read the provider's `/models`. A new admin-only
model `his.mascot.llm.model` holds the list and each row's status. `his.mascot.pipeline._route` picks usable rows,
tries at most two within a time budget, and writes marks in its own committed cursor with `SKIP LOCKED`.

**Tech Stack:** Odoo 19 Community, Python 3.12, `requests` (already used), PostgreSQL.

**Spec:** `docs/superpowers/specs/2026-12-19-his-mascot-model-list-design.md` (V3 spec
`docs/superpowers/specs/2026-12-18-his-mascot-v3-design.md` still binds).

## Global Constraints

- `tools/llm.py` imports only json, time, requests (a test checks it). It never raises and never logs.
- No new Python package.
- New model: ACL `base.group_system` only, full rights; no `base.group_user` ACL (the his_access_base policy test).
- Never log, store or forward a typed message or a card. The only new log line: model name(s) + reason code.
- Marks: own cursor (`self.env.registry.cursor()`), SQL with `FOR UPDATE SKIP LOCKED`, never `write_uid`/`write_date`.
- Model-level reasons: `timeout`, `overloaded`, `refused` -> 15 minutes, on that row only.
- Provider-level reasons: `rate_limited` (429), `key_refused` (401/403), `unreachable` (connect/DNS/TLS) -> 1 minute,
  on every row, no second attempt.
- Budget per question = `timeout + 4` s; each attempt `min(timeout, left)`; attempt 2 only after a model-level failure
  and if >= 2 s left; never a third. A `timeout` on an attempt given less than `timeout` does not mark.
- Usable check BEFORE slot and reservation. One slot and one reservation per question.
- English source strings; complete fr.po and ar.po. Version `19.0.2.1.0`.
- Default list (noupdate data): `qwen/qwen4-35b-a3b` (sequence 10), `minimaxai/minimax-m3.1-flash` (sequence 20).

## Review Focus

1. A model row edited by an admin while staff ask questions: the request must neither wait nor fail (SKIP LOCKED).
2. Key typed wrong (401 on every model): one question tries one model, every row shows "Key refused" for 1 minute,
   fixing the key in Settings clears it at once.
3. Provider without `/models` (self-hosted): the hourly check never marks anything.
4. An employee (not admin) asking a question while rows are down: list read with sudo, marks written without rights.
5. Upgrade of a database where the setting was never stored: default order, no error, parameter cleaned.

Each line is pinned by a test in the task that owns the code (Tasks 2, 3, 4).

---

### Task 1: `llm.py` reports failures and reads `/models`

**Files:**
- Modify: `his_mascot/tools/llm.py`
- Modify: `his_mascot/models/his_mascot_pipeline.py` (only `result, _failure = llm.complete(...)` so the suite stays green)
- Test: `his_mascot/tests/test_llm_client.py`, `his_mascot/tests/test_llm_pipeline.py` (unchanged behaviour)

**Interfaces:**
- Produces: `MODEL_LEVEL = ("timeout", "overloaded", "refused")`, `PROVIDER_LEVEL = ("rate_limited", "key_refused",
  "unreachable")`, `complete(base_url, api_key, payload, timeout) -> (dict | None, str | None)`,
  `list_models(base_url, api_key, timeout) -> set[str] | None`, `MAX_LIST_BODY = 2 * 1024 * 1024`.

- [ ] **Step 1: Adapt existing client tests to the pair, add the failure-code test and `list_models` tests**

`_complete` helper returns `(llm.complete(...), post)`; existing assertions read `[0][0]` for the result.
```python
def test_complete_failure_codes(self):
    cases = [
        (requests.ConnectTimeout(), "unreachable"),
        (requests.ConnectionError(), "unreachable"),
        (requests.exceptions.SSLError(), "unreachable"),
        (requests.ReadTimeout(), "timeout"),
    ]
    for exc, code in cases:
        with patch(POST, side_effect=exc):
            self.assertEqual(llm.complete("http://llm.invalid/v1", "k", {}, 8), (None, code))
    for status, code in (
        (429, "rate_limited"),
        (401, "key_refused"),
        (403, "key_refused"),
        (503, "overloaded"),
        (500, "overloaded"),
        (404, "refused"),
        (400, "refused"),
        (302, "refused"),
    ):
        self.assertEqual(self._complete(FakeResponse(status=status))[0], (None, code))
    self.assertEqual(self._complete(answer({"content": "  "}))[0], (None, None))  # alive, empty
    self.assertEqual(self._complete(FakeResponse(body=b"x" * (llm.MAX_BODY + 1)))[0], (None, "timeout"))
    self.assertEqual(self._complete(FakeResponse(body=b"{not json"))[0], (None, None))  # whole body read: alive


def test_list_models(self):
    good = FakeResponse(body=json.dumps({"data": [{"id": "a/b"}, {"id": "c/d"}]}).encode())
    with patch(GET, return_value=good) as get:
        self.assertEqual(llm.list_models("http://llm.invalid/v1/", "k", 10), {"a/b", "c/d"})
    self.assertEqual(get.call_args.args[0], "http://llm.invalid/v1/models")
    self.assertFalse(get.call_args.kwargs["allow_redirects"])
    for bad in (
        FakeResponse(status=404),
        FakeResponse(body=b"nope"),
        FakeResponse(body=b'{"data": "x"}'),
        FakeResponse(body=b'{"data": []}'),
        FakeResponse(body=b'{"data": [{"id": 3}]}'),
        FakeResponse(body=b" " * (llm.MAX_LIST_BODY + 1)),
    ):
        with patch(GET, return_value=bad):
            self.assertIsNone(llm.list_models("http://llm.invalid/v1", "k", 10))
    with patch(GET, side_effect=requests.ConnectionError()):
        self.assertIsNone(llm.list_models("http://llm.invalid/v1", "k", 10))
```
(`GET = "odoo.addons.his_mascot.tools.llm.requests.get"`; extend `FakeResponse` with `status` if it lacks it.)
`test_deadline_on_a_real_socket` asserts `(None, "timeout")`.

- [ ] **Step 2: Run, expect failures** — `BASE=mascot_base ~/sod-fix/tm.sh mm $PWD his_mascot "" "/his_mascot:TestLlmClient"`;
  Expected: FAIL (tuple vs None, `list_models` missing).
- [ ] **Step 3: Implement** the pair in `complete` (status mapping; `requests.ConnectionError` incl. SSL/connect
  timeout -> `unreachable`, `ReadTimeout` -> `timeout`; deadline/oversize during the body -> `timeout`; a body read
  whole -> `(_parse(...), None)` with a JSON error giving `(None, None)`), and `list_models` (GET, key header if set,
  `allow_redirects=False`, `stream=True`, timeout `(min(3, t), t)`, body cap `MAX_LIST_BODY`, ids must be non-empty
  strings, empty set -> `None`). Pipeline: unpack the pair, behaviour unchanged.
- [ ] **Step 4: Run module tests** — `BASE=mascot_base ~/sod-fix/tm.sh mm $PWD his_mascot "" "/his_mascot"`; Expected: 0 failed.
- [ ] **Step 5: Commit** `[IMP] his_mascot : the model client says why a call failed and reads /models`.

### Task 2: the model list (model, data, settings, migration)

**Files:**
- Create: `his_mascot/models/his_mascot_llm_model.py`, `his_mascot/data/his_mascot_llm_model_data.xml`,
  `his_mascot/views/his_mascot_llm_model_views.xml`, `his_mascot/migrations/19.0.2.1.0/post-migrate.py`
- Modify: `models/__init__.py`, `__manifest__.py` (version, data files), `security/ir.model.access.csv`,
  `models/res_config_settings.py`, `views/res_config_settings_views.xml`, `models/his_mascot_pipeline.py`
  (`_llm_config`, drop `DEFAULT_MODEL`), `tests/common.py`, `tests/test_llm_settings.py`
- Create test: `his_mascot/tests/test_llm_models.py` (add to `tests/__init__.py`)

**Interfaces:**
- Produces: model `his.mascot.llm.model` with `sequence`, `name` (unique, stripped), `down_until`, `down_since`,
  `down_reason` (selection keys = `llm.MODEL_LEVEL + llm.PROVIDER_LEVEL`), `missing`, computed `status` (Char);
  `_usable() -> recordset` (sudo, ordered, not missing, `down_until` empty or <= now); `_clear_marks()` (ORM, sudo);
  xmlids `his_mascot.llm_model_qwen`, `his_mascot.llm_model_minimax`; action `his_mascot.his_mascot_llm_model_action`.
  `_llm_config()` keys: base_url, api_key, timeout, max_tokens, hourly, daily, concurrent (no `model`); `None` if no row.
  `enable_llm(env, users, **params)` no longer sets `model`.

- [ ] **Step 1: Write failing tests** in `test_llm_models.py`:
  - `test_default_list_order`: `_usable().mapped("name") == ["qwen/qwen4-35b-a3b", "minimaxai/minimax-m3.1-flash"]`.
  - `test_usable_skips_down_and_missing`: set (in this transaction) qwen `down_until = now + 5 min` -> only minimax;
    `down_until = now - 1 min` -> both; `missing = True` -> excluded.
  - `test_status_texts`: "Working"; future `down_until` -> starts "Down since" and contains the reason label;
    past `down_until` with `down_since` -> starts "Retrying"; `missing` -> "Not in the provider's list".
  - `test_rename_clears_marks`: a marked row renamed -> `down_until`, `down_since`, `down_reason`, `missing` all False.
  - `test_name_unique_and_stripped`: `"  x/y "` stored `"x/y"`; a second `"x/y"` raises (IntegrityError via
    `mute_logger("odoo.sql_db")` + savepoint).
  - `test_employee_cannot_read`: employee `.with_user(emp).search([])` raises AccessError.
  - `test_config_none_without_rows`: unlink all rows (in transaction) -> `_llm_config()` is None.
  - `test_settings_change_clears_marks`: mark a row, then `res.config.settings.create({"his_mascot_llm_api_key":
    "new"}).execute()` -> marks cleared; same with a new base URL; no change of key/URL/switch -> marks kept.
  - `test_migration_cases`: import the post-migrate module by path (as `test_llm_settings.test_migration_*` do) and
    run `migrate(cr, "19.0.2.0.0")` with: param = `"other/model"` -> row first (sequence < 10), param deleted;
    param = MiniMax -> no duplicate, qwen still first; no param -> list unchanged, no error.
  - In `test_llm_settings.py`: replace `test_default_model` by `test_no_model_field` (settings has no
    `his_mascot_llm_model`); drop `model` from `test_llm_config_none_cases`.
- [ ] **Step 2: Run, expect failures** (model missing).
- [ ] **Step 3: Implement** model, data (noupdate), ACL row
  `access_his_mascot_llm_model_system,...,base.group_system,1,1,1,1`, list view (editable bottom, handle, name,
  status readonly), action, menu next to Helpers, settings: drop the Model field and `his_mascot_llm_model`, add a
  "Models" button like Helpers, help text "The first working model of the list answers.", `set_values` compares the
  stored switch/URL before `super()` and a typed key, then `_clear_marks()`; `write` clears marks when `name` changes;
  migration per the spec; bump version to `19.0.2.1.0`.
- [ ] **Step 4: Run** `his_mascot` + `his_access_base` tests — `BASE=mascot_base ~/sod-fix/tm.sh mm $PWD his_mascot his_access_base "/his_mascot,/his_access_base"`;
  Expected: 0 failed apart from the known local `his_person_core` French lines.
- [ ] **Step 5: Commit** `[IMP] his_mascot : a short ordered list of models in Settings`.

### Task 3: switching in the pipeline

**Files:**
- Modify: `his_mascot/models/his_mascot_pipeline.py`, `his_mascot/models/his_mascot_llm_model.py` (`_mark`, `_clear`)
- Test: `his_mascot/tests/test_llm_pipeline.py`

**Interfaces:**
- Consumes: Task 1 pair + reason tuples; Task 2 `_usable()`, `_llm_config()`.
- Produces: `his.mascot.llm.model._mark(ids, reason, minutes)` and `_clear(ids)` — own cursor, SQL
  `UPDATE his_mascot_llm_model SET ... WHERE id IN (SELECT id FROM his_mascot_llm_model WHERE id = ANY(%s) FOR UPDATE
  SKIP LOCKED)`, `down_since = COALESCE(down_since, now)`; `_clear` only touches rows with a mark;
  `_logger.info("Mascot model %s marked down: %s", names, reason)` in `_mark` only. Constants in the pipeline:
  `MODEL_DOWN_MINUTES = 15`, `PROVIDER_DOWN_MINUTES = 1`, `BUDGET_EXTRA = 4`, `MIN_SECOND_ATTEMPT = 2`.

Tests run against the COMMITTED default rows (the side cursor cannot see rows created in the test transaction); a
tearDown resets their marks through a side cursor, like the existing usage tearDown. Read marks through
`self.registry.cursor()`.

- [ ] **Step 1: Write failing tests** (POST patched with `side_effect` lists; `time.monotonic` patched where the
  budget matters):
  - `test_switches_on_timeout`: `[requests.ReadTimeout(), tool_call("my_leave", "{}")]` -> card; 2 posts; payload
    models `[qwen, minimax]`; side cursor: qwen `down_reason = "timeout"`, `down_until` about now + 15 min; minimax clean.
  - `test_down_model_skipped`: qwen marked (side cursor) -> 1 post, payload model minimax.
  - `test_retried_after_expiry`: qwen `down_until` in the past -> first post uses qwen; success clears its mark.
  - `test_provider_failure_marks_all_one_minute`: 401 on the first -> 1 post only, V1/fallback reply, both rows
    `key_refused`, `down_until` about now + 1 min. Same for 429 (`rate_limited`) and `ConnectionError` (`unreachable`).
  - `test_all_down_no_call_no_reservation`: both marked -> reply is V1/fallback, `requests.post` never called,
    `_reserve` never called, `_acquire_slot` never called.
  - `test_never_a_third_attempt`: add a third committed row (side cursor, cleaned in tearDown); two timeouts -> 2 posts.
  - `test_second_attempt_needs_two_seconds`: first attempt fails after 10.5 s (monotonic patched) -> no second post.
  - `test_short_attempt_timeout_does_not_mark`: first fails (overloaded 503) after 7 s, second gets 5 s and times out
    -> minimax NOT marked, qwen marked `overloaded`.
  - `test_one_reservation_for_two_attempts`: `_reserve` called once.
  - `test_locked_row_does_not_block`: the test transaction writes qwen (row lock); a timeout on qwen -> reply comes
    back (no hang), qwen not marked in the side cursor.
  - `test_mark_leaves_no_user_trace`: after a mark, side cursor `write_uid`/`write_date` unchanged.
  - Adapt `test_model_failure_keeps_v1_answers` (429 now = provider-level, one post) and `test_nothing_logged`
    (timeout now logs exactly `Mascot model ['qwen/qwen4-35b-a3b'] marked down: timeout`, and nothing containing the
    typed text).
  - `test_employee_question_reads_list`: as the plain employee, a switch happens (no AccessError).
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement** `_route` in the spec's order: config -> usable (none: return None) -> slot -> reservation
  -> attempts loop (max 2) with the budget rules -> marks -> V3 tail unchanged.
- [ ] **Step 4: Run** module tests; Expected: 0 failed (local `his_person_core` lines aside).
- [ ] **Step 5: Commit** `[IMP] his_mascot : switch to the next model when one fails`.

### Task 4: hourly check of the provider's list

**Files:**
- Modify: `his_mascot/models/his_mascot_llm_model.py` (`_cron_check_models`), create `his_mascot/data/ir_cron_data.xml`
  (noupdate, hourly, active), manifest
- Test: `his_mascot/tests/test_llm_models.py`

**Interfaces:**
- Consumes: Task 1 `list_models`, Task 2 model and `_llm_config()`.
- Produces: `his.mascot.llm.model._cron_check_models()`; cron xmlid `his_mascot.ir_cron_check_models`.

- [ ] **Step 1: Write failing tests:** `test_cron_marks_missing` (`list_models` patched -> `{"qwen/qwen4-35b-a3b"}`:
  minimax missing, qwen not; then both listed -> both clear); `test_cron_ignores_failure` (`None` -> nothing changes);
  `test_cron_off_does_nothing` (switch off -> `list_models` not called); `test_cron_record_exists` (xmlid, interval
  1 hour, active).
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement** (sudo writes in the cron's own transaction; timeout 10 s; key from the parameter).
- [ ] **Step 4: Run** module tests; Expected: 0 failed.
- [ ] **Step 5: Commit** `[IMP] his_mascot : hourly check of the provider's model list`.

### Task 5: translations, docs, rendering, full checks

**Files:**
- Modify: `his_mascot/i18n/fr.po`, `his_mascot/i18n/ar.po`, `his_mascot/README.md`, `docs/HANDOFF.md`,
  `his_mascot/tests/test_upgrade_guard.py` (needles, if it lists data files or fields)

- [ ] **Step 1:** Export the pot, add every new msgid to fr.po and ar.po (status texts, reason labels, "Models",
  field labels, help); `~/sod-fix/lint.sh` -> LINT-OK.
- [ ] **Step 2:** README "Language model" section: the list, the status, the 15 min / 1 min rules, the hourly check;
  HANDOFF line.
- [ ] **Step 3: Render** Settings > Mascot and the Models list as admin, desktop 1440 and 390x844, fr and ar; a row
  marked down shows "Down since …"; employee cannot open the list. Screenshots looked at.
- [ ] **Step 4: Full checks:** module tests + `his_access_base`; full local CI replay `~/sod-fix/ci.sh mm`; upgrade
  from main's 19.0.2.0.0 with a stored `his_mascot.llm_model` = Qwen -> list Qwen, MiniMax, parameter gone; uninstall
  leaves no table, cron or parameter.
- [ ] **Step 5: Commit** `[I18N] his_mascot : fr/ar of the model list, README, HANDOFF`.
