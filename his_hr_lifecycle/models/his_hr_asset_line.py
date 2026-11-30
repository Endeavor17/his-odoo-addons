from odoo import api, fields, models


class HisHrAssetLine(models.Model):
    """Ce qui est remis au salarie le premier jour (p.2 Δ13) : un actif suivi
    par numero de serie (his_patrimoine, stock.lot) ou un objet libre (cles...).
    Devient la liste de restitution au depart."""

    _name = "his.hr.asset.line"
    _description = "Asset Handed Over"
    _order = "employee_id, id"

    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="cascade")
    hiring_id = fields.Many2one("his.hr.hiring", index="btree_not_null", ondelete="set null")
    lot_id = fields.Many2one("stock.lot", string="Serial Number")
    name = fields.Char(required=True)
    handed_on = fields.Date(readonly=True)
    returned_on = fields.Date(readonly=True)
    ack_id = fields.Many2one("his.hr.acknowledgement", string="Receipt", readonly=True)

    @api.onchange("lot_id")
    def _onchange_lot_id(self):
        if self.lot_id and not self.name:
            self.name = self.lot_id.product_id.name

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") and vals.get("lot_id"):
                vals["name"] = self.env["stock.lot"].browse(vals["lot_id"]).sudo().product_id.name
        return super().create(vals_list)
