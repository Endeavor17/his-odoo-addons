from odoo import api, models

OFF = {"his_on_pay_sheet": False, "his_time_tracked": False}


def _id(value):
    return value.id if isinstance(value, models.BaseModel) else value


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
            if _id(vals.get("contract_type_id")) == vacataire:
                vals.update(OFF)
        return super().create(vals_list)

    def write(self, vals):
        if "contract_type_id" in vals:
            vacataire = self._his_vacataire_id()
            if _id(vals["contract_type_id"]) == vacataire:
                vals = {**vals, **OFF}
            else:
                # Back on a staff contract (create_version copies the vacataire version first).
                leaving = self.filtered(lambda v: v.contract_type_id.id == vacataire)
                back_on = {field: True for field in OFF if field not in vals}
                if leaving and back_on:
                    leaving.sudo().write(back_on)
        return super().write(vals)
