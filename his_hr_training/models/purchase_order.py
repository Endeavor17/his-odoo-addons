from odoo import fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    his_training_event_id = fields.Many2one(
        "event.event", string="Training Session", readonly=True, copy=False, index="btree_not_null"
    )

    def _his_may_certify_service(self, user):
        """Une commande de formation : la RH formation atteste la prestation."""
        if self.his_training_event_id and (
            user.has_group("his_hr_dossier.group_hr_training") or user.has_group("his_hr_dossier.group_hr_head")
        ):
            return True
        return super()._his_may_certify_service(user)

    def write(self, vals):
        res = super().write(vals)
        if "state" in vals:
            self.sudo().his_training_event_id._his_try_confirm()
        return res
