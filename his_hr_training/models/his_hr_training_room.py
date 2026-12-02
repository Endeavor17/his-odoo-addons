from odoo import fields, models


class HisHrTrainingRoom(models.Model):
    """Salle de formation partagee HIS / HTC (W2-07 Δ6) : sans societe, pour
    que les reservations des deux entites se voient."""

    _name = "his.hr.training.room"
    _description = "Training Room"
    _order = "site, name"

    name = fields.Char(required=True)
    site = fields.Char()
    capacity = fields.Integer()
    active = fields.Boolean(default=True)
