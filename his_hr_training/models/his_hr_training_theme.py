from odoo import fields, models


class HisHrTrainingTheme(models.Model):
    _name = "his.hr.training.theme"
    _description = "Training Theme"
    _order = "name"

    name = fields.Char(required=True, translate=True)
    skill_ids = fields.Many2many("hr.skill", string="Skills")
    active = fields.Boolean(default=True)
