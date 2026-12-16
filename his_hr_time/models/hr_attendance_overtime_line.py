from datetime import timedelta

from odoo import api, models
from odoo.tools.float_utils import float_compare

# Les heures pointees depassent souvent la demande de quelques minutes.
HIS_PREAPPROVAL_TOLERANCE_HOURS = 0.25


class HrAttendanceOvertimeLine(models.Model):
    _inherit = "hr.attendance.overtime.line"

    @api.model_create_multi
    def create(self, vals_list):
        # Le natif efface et recree les lignes a chaque presence modifiee :
        # la pre-approbation se rejoue donc a chaque creation.
        lines = super().create(vals_list)
        lines.employee_id._his_check_time_decision()
        lines._his_apply_preapproval()
        return lines

    def write(self, vals):
        self.employee_id._his_check_time_decision()
        self.check_access("write")
        # En sudo : la presence du meme jour se recalcule, meme pour la direction qui ne la lit pas.
        res = super(HrAttendanceOvertimeLine, self.sudo()).write(vals)
        if "employee_id" in vals:
            self.employee_id._his_check_time_decision()
        return res

    def unlink(self):
        self.employee_id._his_check_time_decision()
        return super().unlink()

    def _his_apply_preapproval(self):
        """Approuve les heures supplementaires d'une semaine (lundi-dimanche,
        celle de la regle native des 40 h, qui date l'excedent en fin de
        semaine) quand les demandes approuvees de cette semaine les couvrent ;
        sinon elles restent au pointage."""
        Request = self.env["his.hr.overtime.request"].sudo()
        pending = self.sudo().filtered(lambda line: line.status == "to_approve")
        weeks = {(line.employee_id, line.date - timedelta(days=line.date.weekday())) for line in pending}
        for employee, monday in weeks:
            sunday = monday + timedelta(days=6)
            domain = [("employee_id", "=", employee.id), ("date", ">=", monday), ("date", "<=", sunday)]
            planned = sum(Request.search([*domain, ("state", "=", "approved")]).mapped("hours"))
            if not planned:
                continue
            week_lines = self.sudo().search(domain)
            worked = sum(week_lines.filtered(lambda line: line.status != "refused").mapped("duration"))
            if float_compare(planned + HIS_PREAPPROVAL_TOLERANCE_HOURS, worked, precision_digits=2) >= 0:
                week_lines.filtered(lambda line: line.status == "to_approve").write({"status": "approved"})
