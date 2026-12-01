from odoo import api, models


class HrLeave(models.Model):
    _inherit = "hr.leave"

    def _his_rematch_days(self):
        """Un conge pose, valide, refuse ou annule apres le controle du jour :
        les jours passes qu'il couvre sont recontroles (spec 3 : un conge
        approuve ne laisse jamais d'anomalie)."""
        Anomaly = self.env["his.hr.time.anomaly"]
        for leave in self.sudo().filtered(lambda lv: lv.employee_id and lv.request_date_from):
            Anomaly._his_rematch(leave.request_date_from, leave.request_date_to, leave.employee_id)

    @api.model_create_multi
    def create(self, vals_list):
        leaves = super().create(vals_list)
        leaves._his_rematch_days()
        return leaves

    def write(self, vals):
        before = [(lv.employee_id, lv.request_date_from, lv.request_date_to) for lv in self.sudo()]
        res = super().write(vals)
        if {"state", "request_date_from", "request_date_to", "holiday_status_id", "employee_id"} & vals.keys():
            Anomaly = self.env["his.hr.time.anomaly"]
            for employee, first, last in before:
                if employee and first:
                    Anomaly._his_rematch(first, last, employee)
            self._his_rematch_days()
        return res
