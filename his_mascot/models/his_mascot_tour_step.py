# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models


class HisMascotTourStep(models.Model):
    _name = "his.mascot.tour.step"
    _description = "Mascot tour stop"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    name = fields.Char("Title", required=True, translate=True)
    body = fields.Text("Text", translate=True)
    selector = fields.Char(
        required=True,
        help="CSS selector of the element to show. A stop whose element is absent or hidden is skipped.",
    )
    position = fields.Selection(
        [("bottom", "Below"), ("top", "Above"), ("start", "Before (reading direction)"), ("end", "After")],
        required=True,
        default="bottom",
    )
    open_apps = fields.Boolean("Open the app menu first")
    group_ids = fields.Many2many("res.groups", string="Only for", help="Empty: everybody.")
    active = fields.Boolean(default=True)

    @api.model
    def get_steps(self):
        """Les etapes que l'utilisateur peut voir, dans sa langue. Le navigateur ecarte ensuite celles
        dont la cible est absente de sa page.

        Seule porte des salaries vers ce modele (aucune ACL pour eux, regle d'acces du depot) :
        lecture en sudo, filtree ici par groupe."""
        mine = self.env.user.all_group_ids
        steps = self.sudo().search([]).filtered(lambda s: not s.group_ids or s.group_ids & mine)
        return [
            {
                "id": step.id,
                "title": step.name,
                "body": step.body or "",
                "selector": step.selector,
                "position": step.position,
                "open_apps": step.open_apps,
            }
            for step in steps
        ]
