from odoo import api, fields, models
from odoo.addons.his_hr_evaluation.models.common import RATINGS

from .common import POTENTIALS


class HisHrGpecCategory(models.Model):
    """Categorie de la grille performance x potentiel (GPEC Δ4), « a valider » par la RH."""

    _name = "his.hr.gpec.category"
    _description = "GPEC Category"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    color = fields.Integer()
    description = fields.Text(translate=True)
    suggested_followup = fields.Text(string="Suggested Follow-up", translate=True)
    active = fields.Boolean(default=True)


class HisHrGpecGrid(models.Model):
    """Une case de la grille : performance (echelle de l'evaluation) x potentiel -> categorie."""

    _name = "his.hr.gpec.grid"
    _description = "GPEC Grid Cell"
    _order = "performance desc, potential"

    performance = fields.Selection(RATINGS, required=True)
    potential = fields.Selection(POTENTIALS, required=True)
    category_id = fields.Many2one("his.hr.gpec.category", required=True, ondelete="restrict")

    _cell_uniq = models.Constraint("unique(performance, potential)", "One category per cell of the grid.")

    @api.model
    def _his_category(self, performance, potential):
        if not (performance and potential):
            return self.env["his.hr.gpec.category"]
        return (
            self.sudo().search([("performance", "=", performance), ("potential", "=", potential)], limit=1).category_id
        )
