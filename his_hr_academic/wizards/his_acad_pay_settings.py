from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.his_acad_need import check_group


class HisAcadPaySettings(models.TransientModel):
    """Faculty Affairs keep the company's teacher-pay settings (R6 defaults HR may change) without
    the right to edit the company itself."""

    _name = "his.acad.pay.settings"
    _description = "Teacher Pay Settings"

    absence_hours = fields.Float(string="Hours Deducted per Absence")
    short_progress = fields.Selection(
        [("hold", "Hold for review"), ("pro_rata", "Pay pro rata")], string="Progress under 100 %"
    )
    agreement = fields.Binary(string="Moustachir Agreement")
    agreement_filename = fields.Char(string="Moustachir Agreement File Name")

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        # Appelable par tout compte connecte : l'accord Moustachir est reserve aux Affaires professorales.
        check_group(self.env, "hr")
        company = self.env.company.sudo()
        res.update(
            absence_hours=company.his_acad_absence_hours,
            short_progress=company.his_acad_short_progress,
            agreement=company.his_acad_moustachir_agreement,
            agreement_filename=company.his_acad_moustachir_agreement_filename,
        )
        return res

    def action_save(self):
        self.ensure_one()
        check_group(self.env, "hr")
        if self.absence_hours < 0:
            raise UserError(_("Hours deducted per absence are never negative."))
        company = self.env.company.sudo()
        company.write(
            {
                "his_acad_moustachir_agreement": self.agreement,
                "his_acad_moustachir_agreement_filename": self.agreement_filename,
            }
        )
        rules = {
            "his_acad_absence_hours": self.absence_hours,
            "his_acad_short_progress": self.short_progress or "pro_rata",
        }
        with self.env["his.acad.step"]._his_log_rate_change(company, rules, step="Pay settings changed"):
            company.write(rules)
        return {"type": "ir.actions.act_window_close"}
