from dateutil.relativedelta import relativedelta
from odoo import fields, models

from .his_hr_qvp_answer import COLOURS

TALENT = "his_hr_dossier.group_hr_talent"


class HrEmployee(models.Model):
    """La « vue Talent » (Rec. 39, 41) : indicateurs par personne, Sensibles.
    Jamais sur la fiche normale ; chaque champ porte groups= (lecon pos_hr)."""

    _inherit = "hr.employee"

    his_qvp_colour = fields.Selection(COLOURS, string="Last QVP", compute="_compute_his_talent", groups=TALENT)
    his_satisfaction_last = fields.Integer(string="Last Satisfaction", compute="_compute_his_talent", groups=TALENT)
    his_satisfaction_avg = fields.Float(string="Satisfaction (Year)", compute="_compute_his_talent", groups=TALENT)
    his_anomalies_3m = fields.Integer(
        string="Unjustified Anomalies (3 Months)", compute="_compute_his_talent", groups=TALENT
    )
    his_open_actions = fields.Integer(string="Open Development Actions", compute="_compute_his_talent", groups=TALENT)
    his_retention_open = fields.Boolean(string="Retention Case Open", compute="_compute_his_talent", groups=TALENT)

    def _compute_his_talent(self):
        env = self.env(su=True)
        today = fields.Date.context_today(self)
        year_start = today.replace(month=1, day=1)
        for emp in self:
            answer = env["his.hr.qvp.answer"].search(
                [("employee_id", "=", emp.id), ("state", "=", "done")], order="month desc", limit=1
            )
            ratings = env["his.hr.qvp.rating"].search(
                [("employee_id", "=", emp.id), ("score", "!=", False)], order="month desc"
            )
            year = ratings.filtered(lambda r: r.month >= year_start)
            emp.his_qvp_colour = answer.colour
            emp.his_satisfaction_last = int(ratings[:1].score or 0)
            emp.his_satisfaction_avg = round(sum(int(r.score) for r in year) / len(year), 2) if year else 0
            emp.his_anomalies_3m = env["his.hr.time.anomaly"].search_count(
                [
                    ("employee_id", "=", emp.id),
                    ("state", "in", ("unjustified", "refused")),
                    ("work_date", ">=", today - relativedelta(months=3)),
                ]
            )
            emp.his_open_actions = env["his.hr.development.action"].search_count(
                [("employee_id", "=", emp.id), ("state", "=", "open")]
            )
            emp.his_retention_open = bool(
                env["his.hr.retention.case"].search_count([("employee_id", "=", emp.id), ("state", "!=", "closed")])
            )
