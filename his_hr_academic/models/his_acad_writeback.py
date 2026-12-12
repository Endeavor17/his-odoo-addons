import logging

from odoo import _, api, fields, models

from .his_acad_import import _check_integration, _faculty_affairs_user

_logger = logging.getLogger(__name__)

# Exact strings of the FLP sheet's dropdowns (tatweel included in the second payment value).
CONTRACT_VALUES = ("عقد التدريس", "عقد التدريس بمنهجية الصف المعكوس", "ملحق عقد التدريس")
PAYMENT_VALUES = ("لم تبدأ", "متواصلـة", "تم الدفع")
COLUMN_VALUES = {"contract": CONTRACT_VALUES, "payment_a1": PAYMENT_VALUES, "payment_a2": PAYMENT_VALUES}
MAX_ATTEMPTS = 5


class HisAcadWriteback(models.Model):
    """A value Odoo decided, waiting for n8n to write it into the FLP sheet.
    Only three columns, only the sheet's own dropdown values."""

    _name = "his.acad.writeback"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "FLP Write-back"
    _order = "id desc"
    _rec_name = "row_key"

    sheet = fields.Selection([("flp", "FLP sheet")], default="flp", required=True, readonly=True)
    row_key = fields.Char(string="HIS_ID", required=True, readonly=True, index=True)
    column = fields.Selection(
        [("contract", "Contract"), ("payment_a1", "Payment Annex 01"), ("payment_a2", "Payment Annex 02")],
        required=True,
        readonly=True,
    )
    value = fields.Char(required=True, readonly=True)
    state = fields.Selection(
        [("pending", "Pending"), ("done", "Written"), ("superseded", "Superseded"), ("error", "Error")],
        default="pending",
        required=True,
        readonly=True,
        tracking=True,
    )
    attempts = fields.Integer(readonly=True)

    # Two transactions queueing the same cell at once: the second fails instead of sending both.
    _one_pending_per_cell = models.UniqueIndex(
        "(row_key, \"column\") WHERE state = 'pending'"
    )  # column is a SQL keyword
    last_error = fields.Text(readonly=True)
    # Dry run on the live FLP sheet (Director, 2026-12-11): what W1b would write, never written.
    plan_cell = fields.Char(string="Planned Cell", readonly=True)
    plan_old = fields.Char(string="Current Value", readonly=True)
    plan_new = fields.Char(string="Planned Value", readonly=True)
    plan_on = fields.Datetime(string="Planned On", readonly=True)

    @api.model
    def _his_queue(self, row_key, column, value):
        """Queue a value; a pending older value of the same cell will never be sent."""
        if column not in COLUMN_VALUES or value not in COLUMN_VALUES[column]:
            raise ValueError(f"Not an FLP value Odoo owns: {column}={value!r}")
        if not isinstance(row_key, str) or not row_key.strip():
            raise ValueError("A write-back needs the row's HIS_ID.")
        row_key = row_key.strip()
        Queue = self.sudo()
        # An older value still pending, or given up on, must never reach the sheet now.
        older = Queue.search(
            [("row_key", "=", row_key), ("column", "=", column), ("state", "in", ("pending", "error"))]
        )
        older.activity_ids.unlink()
        older.state = "superseded"
        older.flush_recordset(["state"])  # before the insert, or the one-pending index refuses it
        return Queue.create({"row_key": row_key, "column": column, "value": value})

    @api.model
    def pending(self, limit=100):
        """Called by n8n (W1b): the cells to write, oldest first."""
        _check_integration(self.env)
        limit = max(1, min(int(limit or 100), 500))
        # Lines never planned first, then the oldest plans: live-sheet lines (always pending, dry
        # run) never starve the test-copy ones (review 5.6 I6).
        lines = self.sudo().search([("state", "=", "pending")], order="plan_on asc nulls first, id", limit=limit)
        return [
            {"id": line.id, "sheet": line.sheet, "row_key": line.row_key, "column": line.column, "value": line.value}
            for line in lines
        ]

    @api.model
    def report_plan(self, plans):
        """Called by W1b for rows of the live FLP sheet: the cell and old -> new value it would
        write. Nothing is written; the line stays pending (the queue is the record)."""
        _check_integration(self.env)
        Queue = self.sudo()
        count = 0
        now = fields.Datetime.now()
        for plan in plans or []:
            if not isinstance(plan, dict) or not str(plan.get("id") or "").isdigit():
                continue
            line = Queue.browse(int(plan["id"])).exists()
            if not line or line.state != "pending":
                continue
            line.write(
                {
                    "plan_cell": str(plan.get("cell") or "")[:20],
                    "plan_old": str(plan.get("old") or "")[:200],
                    "plan_new": str(plan.get("new") or "")[:200],
                    "plan_on": now,
                }
            )
            count += 1
        return count

    @api.model
    def confirm(self, done_ids, errors=None):
        """Called by n8n after writing: done_ids written; errors = {id: message} retried,
        until MAX_ATTEMPTS, then Faculty Affairs gets a to-do."""
        _check_integration(self.env)
        Queue = self.sudo()
        Queue.browse(done_ids).exists().filtered(lambda line: line.state == "pending").state = "done"
        for line_id, message in (errors or {}).items():
            line = Queue.browse(int(line_id)).exists()
            if not line or line.state != "pending":
                continue
            line.write({"attempts": line.attempts + 1, "last_error": message})
            if line.attempts >= MAX_ATTEMPTS:
                line.state = "error"
                user = _faculty_affairs_user(self.env)
                if user:
                    line.activity_schedule(
                        "mail.mail_activity_data_todo",
                        user_id=user.id,
                        summary=_("FLP sheet not updated: %(key)s", key=line.row_key),
                        note=message,
                    )
                else:
                    _logger.warning("FLP write-back %s failed: no Faculty Affairs user to notify", line.row_key)
        return True
