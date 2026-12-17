from odoo import fields, models


class HisAcadGroupWizard(models.TransientModel):
    """Spec 2026-12-17: the same module and hours for another student group."""

    _name = "his.acad.group.wizard"
    _description = "Change the Student Group"

    line_id = fields.Many2one("his.acad.sheet.line", required=True, readonly=True)
    module_id = fields.Many2one(related="line_id.module_id")
    semester_id = fields.Many2one(related="line_id.sheet_id.semester_id")
    group_id = fields.Many2one(
        "his.academic.group", string="New Group", required=True, domain="[('semester_id', '=', semester_id)]"
    )

    def action_confirm(self):
        self.ensure_one()
        self.line_id.action_his_change_group(self.group_id)
        return {"type": "ir.actions.act_window_close"}
