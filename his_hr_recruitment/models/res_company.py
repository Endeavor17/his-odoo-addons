from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    his_hr_request_window_start = fields.Date(string="Job Requests Open On")
    his_hr_request_window_end = fields.Date(string="Job Requests Close On")

    def _his_request_window_open(self, day):
        """Fenetre annuelle (W2-06 Δ1). Vide = fermee : rien n'est approuve
        par defaut tant que la RH ne l'a pas ouverte."""
        self.ensure_one()
        start, end = self.his_hr_request_window_start, self.his_hr_request_window_end
        return bool(start and end and start <= day <= end)
