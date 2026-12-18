# HIS Mascot

Zellij, a small welcome guide for staff: two round buttons in the bottom corner (the mascot, and the PDF guide
above her), a greeting with a short spotlight tour on first login, and a chat that answers by rule (a joke for a
bad word, scripted answers, a polite fallback). V1 has no LLM and no access to business data: the chat route takes
one argument, the text, and never logs or stores it. Backend only: nothing loads in the POS, the website or the
portal.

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
- Each user can minimise or hide her; the user menu entry "Show Zellij" brings her back.

## Character

`static/src/img/mascot/` (five SVG files, see its README) and `static/src/mascot/ring.scss`. Validated on
2026-12-18; design notes in `docs/superpowers/specs/2026-12-18-his-mascot-*`. Tour engine: driver.js, vendored in
`static/lib/driverjs/` (see `VENDOR.md`), fetched only when a tour starts.

## Rollback

Uninstall from Apps (or `env['ir.module.module'].search([('name', '=', 'his_mascot')]).button_immediate_uninstall()`
in `odoo shell`). It removes the four tables, the `his_mascot_*` columns on `res_users_settings` and `res_company`,
the guide attachment, the `his_mascot.*` system parameters (uninstall hook) and every record it created. Checked
on a copy of the local base on 2026-12-18:

```sql
SELECT count(*) FROM ir_model_data WHERE module = 'his_mascot';                                  -- 0
SELECT count(*) FROM ir_config_parameter WHERE key LIKE 'his_mascot.%';                          -- 0
SELECT count(*) FROM information_schema.columns
 WHERE table_name IN ('res_users_settings', 'res_company') AND column_name LIKE 'his_mascot_%';  -- 0
SELECT count(*) FROM information_schema.tables WHERE table_name LIKE 'his_mascot_%';             -- 0
```

Odoo's chat bubbles go back to their usual place as soon as the module is gone (it only set a CSS variable).
