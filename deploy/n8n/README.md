# n8n workflows of the academic HR

Spec: `docs/superpowers/specs/2026-12-11-hr-academic-design.md` (section 12). n8n is plumbing
only: it moves rows between the outside sheets and Odoo. Every business rule lives in Odoo
(`his_hr_academic`) and is tested there.

Instance: `n8n.his.edu.dz` (plain docker-compose on the staging VPS). The JSON files here are
exports **without secrets**: credentials are referenced by name only. Never commit a key.

## Credentials (created in the n8n UI, never in this repo)

| Name | Type | What |
|---|---|---|
| `Odoo - svc_n8n_academic` | Header Auth | `Authorization: Bearer <API key of svc_n8n_academic>`. The key belongs to the `svc_n8n_academic` user (service account, role `n8n Academic Service`, group Academic Integration only) and is stored only here. |
| `Google - HIS academic` | Google Service Account | Sheets API. Editor on the Campus+ FLP sheet (W1b writes 3 columns only); Viewer on the Registrar sheet. Added by the Director. |

### Minting the Odoo key (once per database)

Odoo's own screen only makes keys for the logged-in user, and the service account has no
password. An administrator mints it from an `odoo shell` on the server and sends it straight
into the n8n credential, never printing it:
`env["res.users.apikeys"].with_user(env.ref("his_hr_academic.user_svc_n8n_academic")).sudo()._generate(None, "n8n academic", None)`
(no scope, no expiry; revoke it from the user's form to rotate). Check first that no other
account already uses the login `svc_n8n_academic`.

## Workflows

| File | Name | Trigger | What it does |
|---|---|---|---|
| `w0_error_alert.json` | HIS academic - W0 error alert | Error Trigger | Posts the failing workflow, the error and the failing node (or `trigger`) to `his.acad.import/report_failure`. Odoo keeps one error row per workflow and failing node, logs each repeat in its chatter, and gives Faculty Affairs one open to-do. Set W0 as the **error workflow** of every academic workflow. If Odoo itself is down, the failure stays in n8n's execution list. |

| `w6_cv_pool.json` | HIS academic - W6 CV pool (one-off) | By hand | Reads the Faculty Affairs tab `DATA BASE CVs` (**read only**) and sends every row to `his.acad.import/submit` (source `cv_pool`, batches of 50). Row key = personal e-mail, else professional e-mail, else `name:<Full Name (FR or AR)>\|<Phone>`, lower case (`-` counts as empty; a row with none of them is not sent); Odoo stores only its SHA-256. The same key with another name goes to **Needs Review**, never overwrites; a row whose consent is withdrawn erases its pool applicant. Odoo keeps a row when both consent columns are `Yes` or `Status` is `Active`, never `Excluded` (R4-3), as an applicant `In the CV Pool` on the call "Teachers – CV pool"; a row it does not keep leaves no personal data (only its hash). Re-running sends unchanged rows for nothing. Set the sheet id in the Google Sheets node before the run. **Run only with the Director's OK.** |

W1 (FLP read), W1b (FLP write-back), W2 (Registrar catalogue) and W3 (Registrar attendance)
arrive with their process PRs. Rules they must follow:

- Odoo endpoint: `POST <odoo>/json/2/<model>/<method>`, JSON body = the method's keyword
  arguments, header `X-Odoo-Database`, credential `Odoo - svc_n8n_academic`.
- Batches of 50 rows, HTTP retries (3 tries, 5 s apart), error workflow = W0.
- W1b must **never run twice at the same time**: one schedule trigger only, a workflow
  timeout shorter than the schedule interval, and no manual run while it is active. Two
  overlapping runs could write an older value after a newer one.
- **No workflow writes to a live sheet** (Director, 2026-12-11: production sheets with
  sensitive data). The write-back is proven on a HIS-owned **test copy** of the FLP layout
  holding fictional rows only (W1b writes there, columns X / AO / BA keyed on `HIS_ID`), and
  rehearsed on the live FLP sheet in **dry run**: W1b reads it, computes the cell and the
  old → new value it would write, sends that plan to Odoo, and writes nothing. Writing to the
  live sheet would be a later, explicit decision of the Director.

## Importing a workflow

1. n8n UI > Workflows > Import from file, or `POST /api/v1/workflows` with an n8n API key.
2. Check the URL and `X-Odoo-Database` header of each HTTP node (staging: `miniodoo.his.edu.dz`,
   `his_dev`; prod differs).
3. Select the credentials by name, save, activate. **W0 too:** n8n 2.x only runs published
   (active) workflows in production, error workflows included; an inactive W0 never fires.
4. W0 was tested on staging on 2026-12-11 with a temporary workflow failing every minute:
   Odoo received one `n8n_failure` row per workflow and failing node, with the execution link.
