from odoo import fields, models


class HisHrDevelopmentAction(models.Model):
    _inherit = "his.hr.development.action"

    origin = fields.Selection(
        selection_add=[("evaluation", "Annual Evaluation")], ondelete={"evaluation": "set default"}
    )
