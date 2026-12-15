# Document templates edited in the browser (Collabora CODE + own WOPI connector)

Date: 2026-12-15. Module: `his_report_templates`. Follows PR #138 (lost-field check).

## Why

Faculty Affairs' template designers change HR-03 to HR-07 and the pay table by downloading the
`.odt`, editing it in LibreOffice Writer and uploading it. They want to do it inside Odoo.

## Decided by the user (2026-12-15), not re-opened

- Collabora **CODE**, the free edition; no paid seats. A "development edition" notice is fine.
- **Our own WOPI connector**, not `collabora_odoo` (no security review, writes attachments raw).
  OnlyOffice is out (converts ODT to OOXML).
- Saving writes a **draft**, never the template in use. **Apply** is the only way to go live.
- The previous file is kept: one click to go back.
- Staging first. Production is not touched before the user has seen the trial.

## Security model

A py3o template is unsandboxed Python run on the server. Today the gate is the upload wizard,
behind the trusted group `group_template_designer`. The editor must not open a second door.

| Threat | Answer |
|---|---|
| A save changes what is printed | PutFile writes `his.template.draft.file` only. `py3o.template` keeps its global rule: no direct write by anybody |
| Somebody outside the group calls the endpoints | Every call needs a token; the token's user is re-checked (active, still designer) **on every call**, so removing the group cuts an open editor |
| A token is reused elsewhere | Signed by Odoo (`hash_sign`, HMAC-SHA256 with the database secret), scope `his_template_editor`, carries one draft and one user, dies after 1 h. The draft is deleted by Apply or Discard, so its tokens die with it |
| A token leaks through logs | WOPI sends the token in the query string. A logging filter masks it in Odoo's access log; Traefik does not log the editor and WOPI routes; CODE logs at `error` with anonymised user data (at `warning` a failed save prints the token) |
| The WOPI routes are probed from the internet | On the server, Traefik lets only private addresses (the CODE container) reach `/his/wopi/` |
| Another site uses our CODE | `aliasgroup1` = our Odoo only (mode `groups`); only that origin may frame the editor |
| A poisoned or broken file | PutFile accepts a real ODT of 10 MB at most, nothing else. Macros stay off (CODE default) |
| Apply of something nobody tested | Apply re-runs on the server, on the exact bytes shown: ODT, size, lost fields (with the "on purpose" tick), **and a PDF render on one record**. If the draft was saved again meanwhile, Apply refuses |
| The test render shows forbidden data | It goes through `_his_check_print`: report groups + read on the record, and runs with the designer's own rights (not sudo) |

Unchanged: a designer can run code on the server (that is what the group means).

## Data

- `his.template.draft`: `report_id` (unique), `file`, `source_checksum` (to warn when the template in
  use changed since). Who and when = `write_uid` / `write_date`.
  Designers read; nobody writes (sudo after the checks). One shared draft per document: two
  designers in it edit together.
- `his.template.log`: `report_id`, `action` (upload / apply / restore / reset), `note` (fields
  removed on purpose). Who and when = `create_uid` / `create_date`. Designers read; nobody writes.
- `ir.actions.report.his_template_previous_id`: the template replaced last. Replacing the shipped
  file leaves it alone, so "Reset, then start again" never loses the custom template.
- The upload wizard holds the test PDF (a real contract): its owner only, deleted with the draft.
  The draft is not a field of the report: writing a report clears Odoo's caches on every autosave.

## Flow

1. **Edit** (designers, only when the editor is configured): creates the draft from the template in
   use if there is none, then opens the client action `his_template_editor`.
2. The client action asks `get_editor_session` for `{url, token, ttl}`. Odoo reads CODE's
   `/hosting/discovery` (5 s timeout) for the editor path. The page posts the token to CODE in an
   iframe. It renews the token every 30 minutes and when CODE says it expires.
3. CODE calls Odoo:
   - `GET /his/wopi/files/<draft>`: CheckFileInfo
   - `GET /his/wopi/files/<draft>/contents`: GetFile
   - `POST /his/wopi/files/<draft>/contents`: PutFile

   No Lock/Unlock (`SupportsLocks: false`: CODE does not need it), no Save As, no rename.
   401 = bad or expired token, or no longer a designer; 404 = draft gone; 413 = too large; 400 = not an ODT.
4. **Apply** (from the editor, which saves first, or from the list) opens the upload wizard on a
   snapshot of the draft: lost fields, a warning if the template in use changed since the draft was
   started, the record to test on (the latest by default), **Test** to look at the PDF, **Apply**.
   **Discard Draft** is there too.
5. Apply: the checks and the render run again on the server, the draft becomes the template in use,
   the old one becomes "previous", the draft is deleted, the log gets a line.
6. **Restore Previous** swaps the template in use and the previous one (so it can be undone).
   **Reset to default** keeps the uploaded template as previous instead of deleting it. After the very
   first change the previous file is the shipped one: Reset to default is the rollback.

A designer who may not print a document (not in its groups) cannot test it, so cannot Apply it.
Upload stays available to them, as today.

## What the draft changes in the file (and why it prints the same)

`prepare_for_editor`, once, when the draft is created:

- Empty `py3o` fields show their name (`[teacher_name]`). The editor shows a field's declared value;
  all of ours are empty, so every field was invisible and easily deleted. py3o reads the name only.
- `start` / `end` alignments become `left` / `right`. LibreOffice 24.2 (server) and 26.04 (editor)
  read `start` / `end` the opposite way in right-to-left paragraphs: Arabic titles jumped to the left
  on screen, and "fixing" them there would have broken the print. Both versions agree on `left` /
  `right` and keep them when saving.

Checked: the PDF printed from the original and from the file saved by the editor are identical, pixel
for pixel, on all 18 pages of the six templates.

## When CODE is down or not configured

`his_report_templates.collabora_url` (system parameter) is empty: no Edit button, nothing else
changes. Set but not answering: Edit says so and points to Download / Upload, which do not depend on
CODE. A draft already saved can still be applied.

## Staging

- `his-infra/staging`: service `collabora` in the compose, the stock `collabora/code` image **pinned
  by digest**. No font overlay (tried 2026-12-15): CODE ships Amiri, Noto Naskh Arabic, Carlito,
  Caladea and Liberation, and refuses the Carlito 1.104 and Caladea 1.001 of our render container
  ("known-bad font version"), falling back to Noto Sans. Amiri and Liberation have the same metrics;
  with its own Carlito the six academic templates lay out the same (18 pages compared).
- Own subdomain through Traefik, TLS at Traefik, no volume, memory limit, admin console off,
  `home_mode` on (no welcome or feedback pop-up, 20 connections: we have 2 or 3 designers).
- Updates: change the digest in `his-infra`, deploy, open HR-07 once. CODE's rolling releases carry
  the security fixes: to check monthly.

## Out of scope

Creating a new document type, editing other files (attachments), version history beyond the previous
file, a test render on plain uploads, production.
