# Template editor in the browser: implementation plan

Spec: `docs/superpowers/specs/2026-12-15-template-editor-design.md` (its tables are binding).
Branch `feature/template-editor`. Module `his_report_templates` 19.0.1.0.0 → 19.0.1.1.0, no migration.

**Constraints:** source in English, complete `fr.po` and `ar.po`; no server address in this repo
(public); no new dependency; sharp corners; tests first.

1. **Versions and log.** `his_template_previous_id`, `_his_set_template` keeps the replaced template,
   `action_his_restore_template`, `his.template.log`, History button.
   *Tests:* second upload keeps the first, third drops it; restore swaps and can be undone; reset then
   restore; a plain employee cannot restore; nobody writes the log.
2. **Draft and token.** `his.template.draft`, `_his_access_token` / `_his_from_token`.
   *Tests:* token for another draft, altered, expired, of a non-designer, of a designer who lost the
   group, of an archived user: refused. Direct write on the draft or its attachment: refused.
3. **WOPI endpoints** `controllers/wopi.py` + the log filter.
   *Tests (HttpCase):* the three calls; PutFile changes the draft and not `py3o.template` nor the
   printed document; empty body, docx, 11 MB refused; 404 after Discard; token masked in the log.
4. **Apply.** Wizard: `draft_id`, `test_res_id`, `test_pdf`; checks shared with upload;
   `_his_render_py3o_as(..., template_data=)`.
   *Tests:* lost field refused then confirmed; broken expression refused and nothing goes live; draft
   saved meanwhile refused; designer outside the report groups refused; no attachment written by the
   test render; log line and previous file.
5. **Editor page.** `get_editor_session` (discovery), client action, list buttons.
   *Tests:* no URL = no button and a clear message; CODE down = clear message; session URL built on
   the configured host only. Browser check with a local CODE container.
6. **Translations, README, HANDOFF**, version. One independent review, PR, green CI, merge.
7. **Staging.** `his-infra`: Dockerfile, compose service, Traefik labels; deploy; system parameter;
   check by role and by rendering HR-07; measure the bytes of a first and a second opening.
