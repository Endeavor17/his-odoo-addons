from odoo import api, fields, models


class HisHrDepartureLine(models.Model):
    _name = "his.hr.departure.line"
    _description = "Departure Checklist Line"
    _order = "departure_id, kind, id"

    departure_id = fields.Many2one("his.hr.departure", required=True, ondelete="cascade", index=True)
    kind = fields.Selection([("asset", "Asset"), ("access", "Access"), ("handover", "Handover")], required=True)
    name = fields.Char(required=True)
    lot_id = fields.Many2one("stock.lot", string="Asset")
    done = fields.Boolean()
    done_by_id = fields.Many2one("res.users", readonly=True)
    done_on = fields.Date(readonly=True)

    def write(self, vals):
        if vals.get("done"):
            vals = dict(vals, done_by_id=self.env.uid, done_on=fields.Date.today())
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        return super().create(vals_list)
