from odoo import fields, models


class HisAcadDaypart(models.Model):
    """A half-day of the teaching week (availability of a teacher, days of a sheet line)."""

    _name = "his.acad.daypart"
    _description = "Teaching Half-Day"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer()
    weekday = fields.Selection(
        [
            ("sat", "Saturday"),
            ("sun", "Sunday"),
            ("mon", "Monday"),
            ("tue", "Tuesday"),
            ("wed", "Wednesday"),
            ("thu", "Thursday"),
        ],
        required=True,
    )
    period = fields.Selection([("morning", "Morning"), ("afternoon", "Afternoon")], required=True)
