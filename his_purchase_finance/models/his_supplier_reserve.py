# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Reserves du dossier fournisseur, levees une par une (reponse de la Finance du 2026-12-09).

Toute piece manquante ou non conforme, ou toute autre reserve, est inscrite ici ;
le dossier ne se valide qu'une fois toutes les reserves levees.
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError

# Ecrits par le systeme seulement (defauts et levee) : l'historique ne se reecrit pas.
SET_BY_SERVER = {"raised_by_id", "raised_on", "lifted_by_id", "lifted_on", "state"}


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

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(SET_BY_SERVER & set(vals) for vals in vals_list):
            raise UserError(_("Who raised or lifted a reservation, and when, is recorded by the system."))
        reserves = super().create(vals_list)
        for reserve in reserves:
            partner = reserve.partner_id
            partner.message_post(
                body=_(
                    "Reservation raised by %(user)s: %(description)s",
                    user=self.env.user.name,
                    description=reserve.description,
                )
            )
            # Une reserve sur un dossier deja valide le remet en reserve : plus de commande ni de paiement.
            if partner.his_supplier_status == "validated" and self.env["his.purchase.step"]._his_confirming(partner):
                partner.write({"his_supplier_status": "reserve", "his_supplier_status_reason": reserve.description})
        return reserves

    def write(self, vals):
        if not self.env.su:
            if SET_BY_SERVER & set(vals) or "partner_id" in vals:
                raise UserError(_("Who raised or lifted a reservation, and when, is recorded by the system."))
            if self.filtered(lambda r: r.state == "lifted"):
                raise UserError(_("A lifted reservation is kept as it is."))
        return super().write(vals)

    @api.depends("lifted_on")
    def _compute_state(self):
        for reserve in self:
            reserve.state = "lifted" if reserve.lifted_on else "open"

    def action_lift(self):
        self.check_access("write")  # Finance seulement : l'ecriture qui suit est en sudo
        for reserve in self:
            if reserve.state == "lifted":
                raise UserError(_("A lifted reservation is kept as it is."))
            if not (reserve.lift_note or "").strip():
                raise UserError(_("Say how the reservation was lifted before lifting it."))
            reserve.sudo().write({"lifted_by_id": self.env.user.id, "lifted_on": fields.Datetime.now()})
            reserve.partner_id.message_post(
                body=_("Reservation lifted by %(user)s: %(note)s", user=self.env.user.name, note=reserve.lift_note)
            )
        return True
