from odoo import api, fields, models
from odoo.addons.his_hr_dossier.models.his_hr_deadline import OPEN_STATES
from odoo.addons.his_hr_dossier.models.titles import his_title

RESULTS = [("fit", "Fit"), ("fit_restricted", "Fit With Restrictions"), ("unfit", "Unfit")]


class HisHrMedicalVisit(models.Model):
    """Une visite medicale (embauche, periodique, reprise) et son resultat
    (W2-03 Δ8). Le detail des restrictions reste a l'Administration RH."""

    _name = "his.hr.medical.visit"
    _description = "Medical Visit"
    _inherit = ["mail.thread"]
    _order = "date desc, id desc"

    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="cascade")
    kind = fields.Selection(
        [("hiring", "Hiring"), ("periodic", "Periodic"), ("return", "Return to Work"), ("other", "Other")],
        required=True,
        default="periodic",
    )
    date = fields.Date(required=True, default=fields.Date.context_today)
    result = fields.Selection(RESULTS, tracking=True)
    restrictions = fields.Text()

    @api.depends("employee_id", "kind", "date")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = his_title(rec, self.env._("Medical Visit"), rec.employee_id, rec.date)

    @api.model_create_multi
    def create(self, vals_list):
        visits = super().create(vals_list)
        visits.filtered("result")._his_close_deadlines()
        return visits

    def write(self, vals):
        res = super().write(vals)
        if vals.get("result"):
            self._his_close_deadlines()
        return res

    def _his_close_deadlines(self):
        # Un resultat consigne solde la visite attendue (embauche ou reprise).
        self.env["his.hr.deadline"].sudo().search(
            [
                ("employee_id", "in", self.employee_id.ids),
                ("kind", "in", ("medical_visit", "return_visit")),
                ("state", "in", OPEN_STATES),
            ]
        ).action_done()
