import hashlib
import json
import logging

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)

SOURCES = [
    ("flp", "FLP sheet"),
    ("registrar_catalogue", "Registrar catalogue"),
    ("registrar_attendance", "Registrar attendance"),
    ("cv_pool", "CV pool"),
    ("n8n_failure", "n8n failure"),
]
STATES = [("received", "Received"), ("applied", "Applied"), ("review", "Needs Review"), ("error", "Error")]


def _check_integration(env):
    if not (env.su or env.user.has_group("his_hr_academic.group_acad_integration")):
        raise AccessError(_("Only the academic integration account sends sheet rows."))


def _faculty_affairs_user(env):
    """Premier compte actif des Affaires professorales : il recoit les alertes."""
    group = env.ref("his_hr_academic.group_acad_hr")
    return group.sudo().all_user_ids.filtered(lambda u: u.active and not u.share).sorted("id")[:1]


class HisAcadImport(models.Model):
    """One row of an outside sheet, as n8n sent it. Keyed on (source, key) with a
    content hash, so a retry or a re-read of an unchanged row changes nothing."""

    _name = "his.acad.import"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Academic Import Row"
    _order = "write_date desc, id desc"
    _rec_name = "key"

    source = fields.Selection(SOURCES, required=True, readonly=True)
    key = fields.Char(required=True, readonly=True, index=True)
    payload = fields.Json(readonly=True)
    payload_hash = fields.Char(size=64, readonly=True)
    state = fields.Selection(STATES, default="received", required=True, readonly=True)
    message = fields.Text(readonly=True)
    res_model = fields.Char(string="Target Model", readonly=True)
    res_id = fields.Integer(string="Target Record", readonly=True)
    resolution = fields.Json(readonly=True, help="A person's choice for a row that needed review, reused next time.")

    _source_key_unique = models.Constraint("UNIQUE(source, key)", "This row was already received.")

    @api.model
    def submit(self, source, rows):
        """Called by n8n (JSON-2). rows = [{"key": str, "data": dict}]. Returns the count per outcome."""
        _check_integration(self.env)
        if source not in dict(SOURCES) or source == "n8n_failure":
            raise ValueError(f"Unknown source: {source}")
        if any(not isinstance(row, dict) or not str(row.get("key") or "").strip() for row in rows):
            raise ValueError("Each row needs a key.")
        if any(not isinstance(row.get("data") or {}, dict) for row in rows):
            raise ValueError("Each row's data is an object.")
        counts = dict.fromkeys(("applied", "unchanged", "review", "error", "received"), 0)
        # A sheet row is not a conversation: no creation note, no follower.
        Import = self.sudo().with_context(mail_create_nolog=True, mail_create_nosubscribe=True)
        has_handler = hasattr(Import, f"_his_apply_{source}")
        for row in rows:
            key = str(row["key"]).strip()
            data = row.get("data") or {}
            digest = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            rec = Import.search([("source", "=", source), ("key", "=", key)], limit=1)
            # Same content already handled: nothing to do. An error is retried, and so is a row
            # received before its source had a handler.
            if (
                rec
                and rec.payload_hash == digest
                and (rec.state in ("applied", "review") or (rec.state == "received" and not has_handler))
            ):
                counts["unchanged"] += 1
                continue
            vals = {"payload": data, "payload_hash": digest, "state": "received", "message": False}
            if rec:
                rec.write(vals)
            else:
                rec = Import.create({"source": source, "key": key, **vals})
            rec._his_apply()
            counts[rec.state] += 1
        return counts

    def _his_apply(self):
        """Run the source's handler (added by the process PRs) inside a savepoint:
        a failure leaves no partial write and marks the row in error."""
        self.ensure_one()
        handler = getattr(self, f"_his_apply_{self.source}", None)
        if handler is None:
            return
        try:
            with self.env.cr.savepoint():
                handler()
                if self.state == "received":
                    self.state = "applied"
        except Exception as exc:  # pylint: disable=broad-exception-caught
            _logger.warning("Academic import %s/%s failed: %s", self.source, self.key, exc)
            self.write({"state": "error", "message": str(exc)})

    @api.model
    def report_failure(self, workflow, message, key=""):
        """Called by the n8n error workflow (W0). One row per failing workflow and row
        key: a repeat updates it and its chatter; one open to-do for Faculty Affairs."""
        _check_integration(self.env)
        Import = self.sudo().with_context(mail_create_nolog=True, mail_create_nosubscribe=True)
        full_key = f"{workflow}:{key or ''}"
        rec = Import.search([("source", "=", "n8n_failure"), ("key", "=", full_key)], limit=1)
        vals = {"payload": {"workflow": workflow, "key": key}, "state": "error", "message": message}
        if rec:
            rec.write(vals)
        else:
            rec = Import.create({"source": "n8n_failure", "key": full_key, **vals})
        rec.message_post(body=message)
        user = _faculty_affairs_user(self.env)
        if not user:
            _logger.warning("n8n failure %s: no Faculty Affairs user to notify", workflow)
        elif not rec.activity_ids:
            rec.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=user.id,
                summary=_("n8n workflow failed: %(workflow)s", workflow=workflow),
                note=message,
            )
        return rec.id
