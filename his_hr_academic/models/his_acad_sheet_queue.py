import logging
from datetime import datetime

import pytz
from odoo import _, api, fields, models

from .his_acad_import import _check_integration, _faculty_affairs_user
from .his_acad_sheet_row import SHEET_TZ

_logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
# Origine des dates de Google Sheets (numero de serie = jours depuis cette date).
SHEETS_EPOCH = datetime(1899, 12, 30)


class HisAcadSheetRow(models.Model):
    """A renewal answer waiting for n8n (W7) to append it to the Faculty Affairs renewal tab.
    A newer answer of the same renewal supersedes a row still pending."""

    _name = "his.acad.sheet.row"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Renewal Sheet Row"
    _order = "id desc"

    renewal_id = fields.Many2one("his.acad.renewal", string="Renewal", required=True, readonly=True, ondelete="cascade")
    teacher_name = fields.Char(related="renewal_id.teacher_name", string="Teacher")
    tab = fields.Char(string="Sheet Tab", required=True, readonly=True)
    values = fields.Json(readonly=True)
    serial = fields.Float(string="Timestamp (Sheets)", digits=(12, 6), readonly=True)
    email = fields.Char(string="E-mail", readonly=True)
    state = fields.Selection(
        [("pending", "Pending"), ("done", "Written"), ("superseded", "Superseded"), ("error", "Error")],
        default="pending",
        required=True,
        readonly=True,
        tracking=True,
    )
    attempts = fields.Integer(readonly=True)
    last_error = fields.Text(readonly=True)

    @api.model
    def _his_queue(self, renewal):
        """Queue the renewal's answer when its next semester names a sheet tab."""
        tab = renewal.next_semester_id.his_acad_renewal_tab
        if not tab:
            return self
        Queue = self.sudo()
        older = Queue.search([("renewal_id", "=", renewal.id), ("state", "in", ("pending", "error"))])
        older.activity_ids.unlink()
        older.state = "superseded"
        stamp = pytz.utc.localize(renewal.answered_at).astimezone(pytz.timezone(SHEET_TZ)).replace(tzinfo=None)
        return Queue.create(
            {
                "renewal_id": renewal.id,
                "tab": tab,
                "values": renewal._his_sheet_row(),
                # A la seconde, comme la cellule A (le doublon se reconnait a ce numero et a l'e-mail).
                "serial": round((stamp.replace(microsecond=0) - SHEETS_EPOCH).total_seconds() / 86400, 6),
                "email": renewal.person_id.sudo().email or "",
            }
        )

    @api.model
    def pending(self, limit=50):
        """Called by n8n (W7): the rows to append, oldest first."""
        _check_integration(self.env)
        limit = max(1, min(int(limit or 50), 200))
        rows = self.sudo().search([("state", "=", "pending")], order="id", limit=limit)
        return [
            {"id": row.id, "tab": row.tab, "values": row.values, "serial": row.serial, "email": row.email}
            for row in rows
        ]

    @api.model
    def confirm(self, done_ids, errors=None):
        """Called by n8n after appending: done_ids written (or found already written); errors =
        {id: message} retried until MAX_ATTEMPTS, then Faculty Affairs get a to-do."""
        _check_integration(self.env)
        Queue = self.sudo()
        Queue.browse([int(i) for i in done_ids or []]).exists().filtered(lambda r: r.state == "pending").state = "done"
        for row_id, message in (errors or {}).items():
            row = Queue.browse(int(row_id)).exists()
            if not row or row.state != "pending":
                continue
            row.write({"attempts": row.attempts + 1, "last_error": str(message)[:2000]})
            if row.attempts >= MAX_ATTEMPTS:
                row.state = "error"
                user = _faculty_affairs_user(self.env)
                if user:
                    row.activity_schedule(
                        "mail.mail_activity_data_todo",
                        user_id=user.id,
                        summary=_("Renewal sheet not updated: %(teacher)s", teacher=row.teacher_name),
                        note=row.last_error,
                    )
                else:
                    _logger.warning("Renewal sheet row %s failed: no Faculty Affairs user to notify", row.id)
        return True
