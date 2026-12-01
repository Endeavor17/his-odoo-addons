from odoo import api, fields, models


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


class ResourceCalendarLeaves(models.Model):
    _inherit = "resource.calendar.leaves"

    def _his_spans(self):
        """Jours feries (sans ressource) : tout le monde ; sinon, le salarie
        de la ressource (les conges valides passent par hr.leave)."""
        spans = []
        for leave in self.sudo().filtered(lambda lv: not lv.resource_id and lv.date_from and lv.date_to):
            spans.append((leave.date_from.date(), leave.date_to.date()))
        return spans

    def _his_rematch(self, spans):
        Anomaly = self.env["his.hr.time.anomaly"]
        for first, last in spans:
            Anomaly._his_rematch(first, last)

    @api.model_create_multi
    def create(self, vals_list):
        leaves = super().create(vals_list)
        leaves._his_rematch(leaves._his_spans())
        return leaves

    def write(self, vals):
        before = self._his_spans()
        res = super().write(vals)
        if {"date_from", "date_to", "resource_id", "time_type", "calendar_id"} & vals.keys():
            self._his_rematch(before + self._his_spans())
        return res

    def unlink(self):
        before = self._his_spans()
        res = super().unlink()
        self.browse()._his_rematch(before)
        return res
