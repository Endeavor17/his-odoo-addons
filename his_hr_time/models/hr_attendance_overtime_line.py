from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

# Les heures pointees depassent souvent la demande de quelques minutes.
HIS_PREAPPROVAL_TOLERANCE_HOURS = 0.25
# Ce que seule la validation de la semaine pose (TO-BE 02b Δ4).
HIS_DECISION_FIELDS = {"status", "manual_duration", "his_recovered_hours"}


class HrAttendanceOvertimeLine(models.Model):
    _inherit = "hr.attendance.overtime.line"

    his_recovered_hours = fields.Float(
        string="Recovered Hours", readonly=True, help="Approved hours given back as time off instead of being paid."
    )
    his_department_id = fields.Many2one(related="employee_id.department_id", string="Department", store=True)

    @api.model_create_multi
    def create(self, vals_list):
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
        if not self.env.su and HIS_DECISION_FIELDS & vals.keys():
            raise AccessError(_("Overtime is approved by validating its week (Attendance > Overtime Weeks)."))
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
