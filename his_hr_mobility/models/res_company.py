from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    his_hr_mobility_window_start = fields.Date(string="Mobility Requests Open On")
    his_hr_mobility_window_end = fields.Date(string="Mobility Requests Close On")

    def _his_mobility_window_open(self, day):
        """Fenetre des demandes de mobilite (Rec. 33). Vide = ouverte toute l'annee."""
        self.ensure_one()
        start, end = self.his_hr_mobility_window_start, self.his_hr_mobility_window_end
        return (not start or start <= day) and (not end or day <= end)
