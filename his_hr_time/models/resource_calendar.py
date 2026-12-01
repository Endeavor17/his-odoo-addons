from odoo import fields, models


class ResourceCalendar(models.Model):
    _inherit = "resource.calendar"

    his_day_start_hour = fields.Float(
        string="Work Day Starts At",
        default=0.0,
        help="Punches before this hour belong to the previous work day. Set 12 for a night shift "
        "from 20:00 to 06:00 so the whole shift is one work day.",
    )

    _his_day_start_hour_range = models.Constraint(
        "CHECK(his_day_start_hour >= 0 AND his_day_start_hour < 24)",
        "The work day starts at an hour between 0 and 24.",
    )
