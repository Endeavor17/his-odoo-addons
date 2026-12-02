from odoo import fields, models


class EventRegistration(models.Model):
    _inherit = "event.registration"

    his_need_ids = fields.Many2many("his.hr.training.need", string="Training Needs")
