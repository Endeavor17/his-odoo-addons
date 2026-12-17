from odoo import api, fields, models


class HisAcadDropWizard(models.TransientModel):
    """Spec 2026-12-17: a module leaves the teacher's semester, with the reason and the hours taught."""

    _name = "his.acad.drop.wizard"
    _description = "Drop a Module"

    line_id = fields.Many2one("his.acad.sheet.line", required=True, readonly=True)
    module_id = fields.Many2one(related="line_id.module_id")
    planned_hours = fields.Float(related="line_id.planned_hours")
    reason = fields.Text(required=True)
    hours_taught = fields.Float(
        help="Pre-filled with the hours the Registrar's progress gives today, absences deducted."
    )

    @api.model
    def default_get(self, fields_list):
        vals = super().default_get(fields_list)
        line = self.env["his.acad.sheet.line"].browse(vals.get("line_id") or self.env.context.get("default_line_id"))
        if line and "hours_taught" in fields_list and "default_hours_taught" not in self.env.context:
            vals["hours_taught"] = line._his_hours_taught_default()
        return vals

    def action_confirm(self):
        self.ensure_one()
        self.line_id.action_his_drop(self.reason, self.hours_taught)
        return {"type": "ir.actions.act_window_close"}
