from odoo import fields, models


class HisAcadRenewalAssignWizard(models.TransientModel):
    """10.2: the programme head ticks the modules of the next semester (the wished ones first)."""

    _name = "his.acad.renewal.assign.wizard"
    _description = "Assign Modules"

    renewal_id = fields.Many2one("his.acad.renewal", required=True, ondelete="cascade")
    module_ids = fields.Many2many("his.academic.module", string="Modules", required=True)

    def action_confirm(self):
        self.ensure_one()
        return self.renewal_id.action_his_assign(self.module_ids)
