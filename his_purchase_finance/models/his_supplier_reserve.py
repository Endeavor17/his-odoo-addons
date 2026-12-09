# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Reserves du dossier fournisseur, levees une par une (reponse de la Finance du 2026-12-09).

Toute piece manquante ou non conforme, ou toute autre reserve, est inscrite ici ;
le dossier ne se valide qu'une fois toutes les reserves levees.
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class HisSupplierReserve(models.Model):
    _name = "his.supplier.reserve"
    _description = "Supplier File Reservation"
    _order = "state, raised_on desc, id desc"

    partner_id = fields.Many2one("res.partner", string="Supplier", required=True, index=True, ondelete="cascade")
    description = fields.Text(string="Reservation", required=True)
    raised_by_id = fields.Many2one("res.users", string="Raised By", default=lambda self: self.env.user, readonly=True)
    raised_on = fields.Datetime(string="Raised On", default=fields.Datetime.now, readonly=True)
    lift_note = fields.Text(string="How It Was Lifted")
    lifted_by_id = fields.Many2one("res.users", string="Lifted By", readonly=True)
    lifted_on = fields.Datetime(string="Lifted On", readonly=True)
    state = fields.Selection(
        [("open", "Open"), ("lifted", "Lifted")], compute="_compute_state", store=True, string="Status"
    )

    @api.depends("lifted_on")
    def _compute_state(self):
        for reserve in self:
            reserve.state = "lifted" if reserve.lifted_on else "open"

    def action_lift(self):
        for reserve in self:
            if not (reserve.lift_note or "").strip():
                raise UserError(_("Say how the reservation was lifted before lifting it."))
            reserve.write({"lifted_by_id": self.env.user.id, "lifted_on": fields.Datetime.now()})
            reserve.partner_id.message_post(
                body=_("Reservation lifted by %(user)s: %(note)s", user=self.env.user.name, note=reserve.lift_note)
            )
        return True
