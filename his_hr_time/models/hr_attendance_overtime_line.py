from odoo import api, models
from odoo.tools.float_utils import float_compare


class HrAttendanceOvertimeLine(models.Model):
    _inherit = "hr.attendance.overtime.line"

    @api.model_create_multi
    def create(self, vals_list):
        # Le natif efface et recree les lignes a chaque presence modifiee :
        # la pre-approbation se rejoue donc a chaque creation.
        lines = super().create(vals_list)
        lines._his_apply_preapproval()
        return lines

    def _his_apply_preapproval(self):
        """Approuve les heures du jour quand les demandes approuvees de la
        responsable les couvrent toutes ; sinon elles restent au pointage."""
        Request = self.env["his.hr.overtime.request"].sudo()
        pending = self.sudo().filtered(lambda line: line.status == "to_approve")
        for (employee, day), _lines in pending.grouped(lambda line: (line.employee_id, line.date)).items():
            planned = sum(
                Request.search(
                    [("employee_id", "=", employee.id), ("date", "=", day), ("state", "=", "approved")]
                ).mapped("hours")
            )
            if not planned:
                continue
            day_lines = self.sudo().search([("employee_id", "=", employee.id), ("date", "=", day)])
            if float_compare(planned, sum(day_lines.mapped("duration")), precision_digits=2) >= 0:
                day_lines.filtered(lambda line: line.status == "to_approve").write({"status": "approved"})
