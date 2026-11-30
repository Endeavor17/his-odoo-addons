from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class HisHrDepartureLine(models.Model):
    _name = "his.hr.departure.line"
    _description = "Departure Checklist Line"
    _order = "departure_id, kind, id"

    departure_id = fields.Many2one("his.hr.departure", required=True, ondelete="cascade", index=True)
    kind = fields.Selection([("asset", "Asset"), ("access", "Access"), ("handover", "Handover")], required=True)
    name = fields.Char(required=True)
    # Cle stable des lignes d'acces : le libelle est traduit, il ne sert pas de cle.
    access = fields.Selection(
        [
            ("odoo", "Odoo account"),
            ("email", "Email"),
            ("badge", "Badge"),
            ("directory", "Directory account"),
            ("chats", "Group chats"),
        ],
        readonly=True,
    )
    lot_id = fields.Many2one("stock.lot", string="Asset")
    asset_line_id = fields.Many2one("his.hr.asset.line", string="Item Handed Over", readonly=True)
    done = fields.Boolean()
    done_by_id = fields.Many2one("res.users", readonly=True)
    done_on = fields.Date(readonly=True)

    @api.model
    def _his_access_labels(self):
        return list(self._fields["access"]._description_selection(self.env))

    def write(self, vals):
        if not self.env.su and not self.env.user.has_group("hr.group_hr_user") and set(vals) - {"done"}:
            raise AccessError(_("Outside HR, a checklist line can only be ticked."))
        if vals.get("done"):
            vals = dict(vals, done_by_id=self.env.uid, done_on=fields.Date.today())
        res = super().write(vals)
        if "done" in vals:
            # Un objet libre rendu (ou repris) date sa ligne de remise.
            self.sudo().asset_line_id.returned_on = fields.Date.today() if vals["done"] else False
        return res
