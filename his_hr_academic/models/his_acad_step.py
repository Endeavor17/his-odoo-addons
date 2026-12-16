from contextlib import contextmanager

from odoo import _, api, fields, models
from odoo.exceptions import UserError

DECISIONS = [
    ("done", "Done"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
    ("on_hold", "On Hold"),
    ("released", "Released"),
]
NEEDS_REASON = ("rejected", "on_hold")


class HisAcadStep(models.Model):
    """Decision log of the academic processes (shape of his.purchase.step): who, when,
    what, why. Written in sudo, read-only for everyone, kept when the record goes.

    Read: Faculty Affairs only. A process PR that shows the Decisions tab to another group
    grants it read with an ir.rule on its own res_model (reasons can name teachers)."""

    _name = "his.acad.step"
    _description = "Academic Decision"
    _order = "date desc, id desc"
    _rec_name = "step"

    res_model = fields.Char(string="Model", required=True, readonly=True, index=True)
    res_id = fields.Many2oneReference(
        string="Record", model_field="res_model", required=True, readonly=True, index=True
    )
    res_name = fields.Char(string="Record Name", readonly=True)
    step = fields.Char(required=True, readonly=True)
    user_id = fields.Many2one("res.users", string="Done By", required=True, readonly=True, index=True)
    date = fields.Datetime(default=fields.Datetime.now, required=True, readonly=True)
    decision = fields.Selection(DECISIONS, default="done", required=True, readonly=True)
    reason = fields.Text(readonly=True)

    @api.model
    def _his_log(self, record, step, decision="done", reason=False):
        """One line per record. A rejection or a hold without a reason is refused."""
        if decision not in dict(DECISIONS):
            raise ValueError(f"Unknown decision: {decision}")
        reason = (reason or "").strip() or False
        if decision in NEEDS_REASON and not reason:
            raise UserError(_("Give the reason for this decision."))
        lines = self.sudo().create(
            [
                {
                    "res_model": rec._name,
                    "res_id": rec.id,
                    "res_name": rec.display_name,
                    "step": step,
                    "user_id": self.env.uid,
                    "decision": decision,
                    "reason": reason,
                }
                for rec in record
            ]
        )
        return lines.with_env(self.env)

    # --- Rate grids, pay settings: what a person changes leaves a line (data files and migrations do not) ---

    @staticmethod
    def _his_shown(value):
        return f"{value:g}" if isinstance(value, float) else str(value or "-")

    @api.model
    def _his_log_rate(self, rates, step, names):
        if not self.env.su:
            for rate in rates:
                self._his_log(rate, step, reason=", ".join(f"{n}: {self._his_shown(rate[n])}" for n in names))

    @contextmanager
    def _his_log_rate_change(self, rates, vals, step="Rate changed"):
        before = {rate: {n: rate[n] for n in vals} for rate in rates} if not self.env.su else {}
        yield
        for rate, old in before.items():
            changes = [
                f"{n}: {self._his_shown(value)} -> {self._his_shown(rate[n])}"
                for n, value in old.items()
                if rate[n] != value
            ]
            if changes:
                self._his_log(rate, step, reason=", ".join(changes))


class HisAcadStepsMixin(models.AbstractModel):
    """Gives a process record its read-only "Decisions" tab."""

    _name = "his.acad.steps.mixin"
    _description = "Academic Decisions Mixin"

    his_step_ids = fields.Many2many("his.acad.step", string="Decisions", compute="_compute_his_step_ids")

    def _compute_his_step_ids(self):
        steps = self.env["his.acad.step"].sudo().search([("res_model", "=", self._name), ("res_id", "in", self.ids)])
        for record in self:
            record.his_step_ids = steps.filtered_domain([("res_id", "=", record.id)])

    def _his_open_reason(self, method, title):
        """Opens the reason dialog that calls `method(reason=...)` on these records."""
        return {
            "type": "ir.actions.act_window",
            "name": title,
            "res_model": "his.acad.reason.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_res_model": self._name, "default_res_ids": self.ids, "default_method": method},
        }
