# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models

from ..helpers import HELPERS


class HisMascotHelper(models.Model):
    """Un enregistrement par aide : l'admin l'eteint ou la reserve a des groupes."""

    _name = "his.mascot.helper"
    _description = "Mascot helper"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    name = fields.Char("Key", required=True, readonly=True)
    label = fields.Char(required=True, translate=True)
    active = fields.Boolean(default=True)
    group_ids = fields.Many2many("res.groups", string="Only for", help="Empty: everybody who may use the model.")

    _name_unique = models.Constraint("UNIQUE(name)", "A helper exists only once.")

    @api.model
    def _offered(self, user):
        """Les aides proposees a cette personne : actives, de son groupe, et dont elle lit deja les modeles."""
        env = self.env(user=user, su=False)
        mine = user.sudo().all_group_ids
        offered = []
        for record in self.sudo().search([]):
            helper = HELPERS.get(record.name)
            if helper and (not record.group_ids or record.group_ids & mine) and helper.available(env):
                offered.append(helper)
        return offered
