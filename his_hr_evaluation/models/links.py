from odoo import api, fields, models

from .common import RATINGS

TALENT_DIRECTOR = "his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_director"
HEAD = "his_hr_dossier.group_hr_head"


def _latest_evaluation(env, employee):
    """Derniere evaluation partagee ou terminee ; vide pour la personne elle-meme
    (calcul en sudo : les champs portent `groups=`, jamais `related`)."""
    employee = employee.sudo()
    if not employee or (employee.user_id and employee.user_id == env.user):
        return env["his.hr.evaluation"].sudo()
    return (
        env["his.hr.evaluation"]
        .sudo()
        .search([("employee_id", "=", employee.id), ("state", "in", ("shared", "done"))], order="year desc", limit=1)
    )


class HisHrMobilityRequest(models.Model):
    _inherit = "his.hr.mobility.request"

    his_evaluation_id = fields.Many2one(
        "his.hr.evaluation", string="Latest Evaluation", compute="_compute_his_evaluation", groups=TALENT_DIRECTOR
    )
    his_evaluation_rating = fields.Selection(
        RATINGS, string="Latest Overall Rating", compute="_compute_his_evaluation", groups=TALENT_DIRECTOR
    )

    @api.depends("employee_id")
    @api.depends_context("uid")
    def _compute_his_evaluation(self):
        for req in self:
            ev = _latest_evaluation(self.env, req.employee_id)
            req.his_evaluation_id = ev
            req.his_evaluation_rating = ev.overall_rating


class HisHrContractReview(models.Model):
    _inherit = "his.hr.contract.review"

    his_evaluation_id = fields.Many2one(
        "his.hr.evaluation", string="Latest Evaluation", compute="_compute_his_evaluation", groups=HEAD
    )
    his_evaluation_rating = fields.Selection(
        RATINGS, string="Latest Overall Rating", compute="_compute_his_evaluation", groups=HEAD
    )
    his_evaluation_renewal = fields.Selection(
        [("renew", "Renew"), ("end", "Do Not Renew"), ("none", "No Opinion")],
        string="Evaluator's Renewal Recommendation",
        compute="_compute_his_evaluation",
        groups=HEAD,
    )

    @api.depends("employee_id")
    @api.depends_context("uid")
    def _compute_his_evaluation(self):
        for review in self:
            ev = _latest_evaluation(self.env, review.employee_id)
            review.his_evaluation_id = ev
            review.his_evaluation_rating = ev.overall_rating
            review.his_evaluation_renewal = ev.private_id.renewal
