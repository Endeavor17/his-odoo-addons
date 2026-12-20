from odoo import fields, models


class HisHrDevelopmentAction(models.Model):
    _inherit = "his.hr.development.action"

    origin = fields.Selection(selection_add=[("gpec", "GPEC")], ondelete={"gpec": "set default"})


class HisHrTrainingNeed(models.Model):
    _inherit = "his.hr.training.need"

    source = fields.Selection(selection_add=[("gpec", "GPEC")], ondelete={"gpec": "set default"})
