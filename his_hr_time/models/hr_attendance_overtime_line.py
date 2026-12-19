from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

# Les heures pointees depassent souvent la demande de quelques minutes.
HIS_PREAPPROVAL_TOLERANCE_HOURS = 0.25


class HrAttendanceOvertimeLine(models.Model):
    _inherit = "hr.attendance.overtime.line"

    his_recovered_hours = fields.Float(
        string="Recovered Hours", readonly=True, help="Approved hours given back as time off instead of being paid."
    )
    his_department_id = fields.Many2one(related="employee_id.department_id", string="Department", store=True)

    def _his_system_only(self):
        # Les lignes viennent des presences (le coeur les recalcule en sudo) et ne
        # s'approuvent qu'en validant leur semaine : personne ne les touche a la main.
        if not self.env.su:
            raise AccessError(_("Overtime is approved by validating its week (Attendance > Overtime Weeks)."))

    @api.model_create_multi
    def create(self, vals_list):
        self._his_system_only()
        # Le natif efface et recree les lignes a chaque presence modifiee : la
        # decision d'une semaine deja validee se rejoue a chaque creation.
        lines = super().create(vals_list)
        lines.employee_id._his_check_time_decision()
        weeks = {(line.employee_id.id, line.date - timedelta(days=line.date.weekday())) for line in lines}
        Week = self.env["his.hr.overtime.week"].sudo()
        for employee_id, monday in weeks:
            Week.search(
                [("employee_id", "=", employee_id), ("week_start", "=", monday), ("state", "=", "validated")]
            )._his_apply_to_lines()
        return lines

    def write(self, vals):
        self._his_system_only()
        return super().write(vals)

    def unlink(self):
        self._his_system_only()
        return super().unlink()
