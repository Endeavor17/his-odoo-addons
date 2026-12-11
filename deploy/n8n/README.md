# n8n workflows of the academic HR

Spec: `docs/superpowers/specs/2026-12-11-hr-academic-design.md` (section 12). n8n is plumbing
only: it moves rows between the outside sheets and Odoo. Every business rule lives in Odoo
(`his_hr_academic`) and is tested there.

Instance: `n8n.his.edu.dz` (plain docker-compose on the staging VPS). The JSON files here are
exports **without secrets**: credentials are referenced by name only. Never commit a key.

## Credentials (created in the n8n UI, never in this repo)

| Name | Type | What |
|---|---|---|
| `Odoo - svc_n8n_academic` | Header Auth | `Authorization: Bearer <API key of svc_n8n_academic>`. The key is minted on each Odoo database for the `svc_n8n_academic` user (service account, role `n8n Academic Service`, group Academic Integration only) and stored only here. |
| `Google - HIS academic` | Google Service Account | Sheets API. Editor on the Campus+ FLP sheet (W1b writes 3 columns only); Viewer on the Registrar sheet. Added by the Director. |

## Workflows

| File | Name | Trigger | What it does |
|---|---|---|---|
| `w0_error_alert.json` | HIS academic - W0 error alert | Error Trigger | Posts the failing workflow, the error and the last node to `his.acad.import/report_failure`. Odoo keeps one error row per workflow and row key and gives Faculty Affairs one to-do. Set W0 as the **error workflow** of every academic workflow. If Odoo itself is down, the failure stays in n8n's execution list. |

W1 (FLP read), W1b (FLP write-back), W2 (Registrar catalogue), W3 (Registrar attendance) and
W6 (CV pool, one-off) arrive with their process PRs. Rules they must follow:

- Odoo endpoint: `POST <odoo>/json/2/<model>/<method>`, JSON body = the method's keyword
  arguments, header `X-Odoo-Database`, credential `Odoo - svc_n8n_academic`.
- Batches of 50 rows, HTTP retries with backoff (3 tries), error workflow = W0.
- W1b must **never run twice at the same time** (n8n setting "Timeout"/single execution):
  two overlapping runs could write an older value after a newer one.
- Nothing writes to a Google Sheet except W1b, and W1b only writes the FLP columns contract
  (X), payment annex 01 (AO) and payment annex 02 (BA), keyed on `HIS_ID`.

## Importing a workflow

1. n8n UI > Workflows > Import from file, or `POST /api/v1/workflows` with an n8n API key.
2. Check the URL and `X-Odoo-Database` header of each HTTP node (staging: `miniodoo.his.edu.dz`,
   `his_dev`; prod differs).
3. Select the credentials by name, save, activate.
