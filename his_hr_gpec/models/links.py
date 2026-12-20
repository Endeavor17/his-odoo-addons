from odoo import api, fields, models


class HisHrDevelopmentAction(models.Model):
    _inherit = "his.hr.development.action"

    origin = fields.Selection(selection_add=[("gpec", "GPEC")], ondelete={"gpec": "set default"})


class HisHrTrainingNeed(models.Model):
    _inherit = "his.hr.training.need"

    source = fields.Selection(selection_add=[("gpec", "GPEC")], ondelete={"gpec": "set default"})


def _latest_review(env, employee, domain, sudo=True):
    """Derniere revue GPEC de la personne ; vide quand la personne se lit elle-meme."""
    employee = employee.sudo()
    Review = env["his.hr.gpec.review"].sudo(sudo)
    if not employee or (employee.user_id and employee.user_id == env.user):
        return Review
    return Review.search([("employee_id", "=", employee.id), *domain], order="year desc", limit=1)


class HisHrContractReview(models.Model):
    _inherit = "his.hr.contract.review"

    his_gpec_non_renewal = fields.Boolean(
        string="GPEC: Do Not Renew", compute="_compute_his_gpec", groups="his_hr_dossier.group_hr_head"
    )
    his_gpec_year = fields.Integer(
        string="GPEC Year", compute="_compute_his_gpec", groups="his_hr_dossier.group_hr_head"
    )

    @api.depends("employee_id")
    @api.depends_context("uid")
    def _compute_his_gpec(self):
        for review in self:
            # La derniere revue decidee fait foi : un ancien « ne pas renouveler » ne revient pas.
            gpec = _latest_review(self.env, review.employee_id, [("sheet_id.state", "=", "done")])
            review.his_gpec_non_renewal = gpec.non_renewal_approved
            review.his_gpec_year = gpec.year if gpec.non_renewal_approved else 0


class HisHrMobilityRequest(models.Model):
    _inherit = "his.hr.mobility.request"

    his_gpec_category_id = fields.Many2one(
        "his.hr.gpec.category",
        string="GPEC Category",
        compute="_compute_his_gpec",
        groups="his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_director",
    )

    @api.depends("employee_id")
    @api.depends_context("uid")
    def _compute_his_gpec(self):
        for req in self:
            req.his_gpec_category_id = _latest_review(
                self.env, req.employee_id, [("sheet_id.state", "=", "done"), ("category_id", "!=", False)], sudo=False
            ).category_id


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    his_gpec_review_count = fields.Integer(
        compute="_compute_his_gpec_review_count",
        groups="his_hr_dossier.group_hr_talent,his_hr_dossier.group_hr_director",
    )

    def _compute_his_gpec_review_count(self):
        # Sous les regles du lecteur : ni sa propre revue, ni les fiches du Directeur pour la RH.
        Review = self.env["his.hr.gpec.review"]
        for emp in self:
            emp.his_gpec_review_count = Review.search_count([("employee_id", "=", emp.id)])

    def action_his_gpec_reviews(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("his_hr_gpec.action_his_gpec_review")
        action.update({"domain": [("employee_id", "=", self.id)], "context": {}})
        return action
