from odoo import fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    his_training_event_id = fields.Many2one(
        "event.event", string="Training Session", readonly=True, copy=False, index="btree_not_null"
    )
