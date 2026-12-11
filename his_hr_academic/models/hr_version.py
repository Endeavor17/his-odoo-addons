from odoo import api, models

OFF = {"his_on_pay_sheet": False, "his_time_tracked": False}


class HrVersion(models.Model):
    _inherit = "hr.version"

    def _his_vacataire_id(self):
        return self.env.ref("his_hr_base.contract_type_dz_vacataire").id

    # Un vacataire est paye a l'heure par le RH academique : hors feuille de paie mensuelle
    # (PC Paie) et hors anomalies de pointage. Un salarie qui enseigne garde sa version.
    @api.model_create_multi
    def create(self, vals_list):
        vacataire = self._his_vacataire_id()
        for vals in vals_list:
            if vals.get("contract_type_id") == vacataire:
                vals.update(OFF)
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("contract_type_id") and vals["contract_type_id"] == self._his_vacataire_id():
            vals = {**vals, **OFF}
        return super().write(vals)
