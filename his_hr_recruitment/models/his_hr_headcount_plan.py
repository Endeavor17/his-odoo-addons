from odoo import fields, models


class HisHrHeadcountPlan(models.Model):
    """Le plan d'effectifs (p.1 Δ2). Livre vide : sans ligne, une demande est
    hors plan et monte au directeur."""

    _name = "his.hr.headcount.plan"
    _description = "Headcount Plan"
    _order = "year desc, job_id"

    year = fields.Integer(required=True, default=lambda self: fields.Date.today().year)
    job_id = fields.Many2one("hr.job", string="Job Position", required=True, ondelete="cascade")
    planned = fields.Integer(string="Planned Headcount", required=True)

    _year_job_uniq = models.Constraint("unique(year, job_id)", "One plan line per job and year.")
