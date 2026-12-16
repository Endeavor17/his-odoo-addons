# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, fields, models
from odoo.addons.his_access_base.models.separation import holders
from odoo.exceptions import AccessError


class HisControlOverlap(models.TransientModel):
    """Les comptes qui tiennent deux roles incompatibles, releves a l'ouverture de l'ecran."""

    _name = "his.control.overlap"
    _description = "Incompatible Roles"
    _order = "user_id, id"

    user_id = fields.Many2one("res.users", string="Person", readonly=True)
    first_group_id = fields.Many2one("res.groups", string="First Role", readonly=True)
    second_group_id = fields.Many2one("res.groups", string="Second Role", readonly=True)
    reason = fields.Char(string="Why They Are Separate", readonly=True)

    def action_his_open(self):
        if not self.env.user.has_group("his_control.group_controller"):
            raise AccessError(_("This list is for the internal controller."))
        rows = self.sudo().create(
            [
                {
                    "user_id": user.id,
                    "first_group_id": self.env.ref(first).id,
                    "second_group_id": self.env.ref(second).id,
                    "reason": reason._translate(self.env.lang or "en_US"),
                }
                for (user, first, second), reason in holders(self.env).items()
            ]
        )
        return {
            "type": "ir.actions.act_window",
            "name": _("Incompatible Roles"),
            "res_model": self._name,
            "view_mode": "list",
            "domain": [("id", "in", rows.ids)],
        }
