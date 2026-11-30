from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class HisHrSalaryGrid(models.Model):
    """La grille de salaire (p.1 Δ10). Livree vide : sans ligne, toute offre
    est une exception que le directeur valide."""

    _name = "his.hr.salary.grid"
    _description = "Salary Grid"
    _order = "job_id"

    job_id = fields.Many2one("hr.job", string="Job Position", required=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    wage_min = fields.Monetary(string="Minimum", required=True)
    wage_max = fields.Monetary(string="Maximum", required=True)

    _job_uniq = models.Constraint("unique(job_id)", "One salary range per job.")

    @api.constrains("wage_min", "wage_max")
    def _check_range(self):
        if self.filtered(lambda g: g.wage_min > g.wage_max):
            raise ValidationError(_("The minimum cannot exceed the maximum."))

    @api.model
    def _his_contains(self, job, wage):
        grid = self.sudo().search([("job_id", "=", job.id)], limit=1)
        return bool(grid) and grid.wage_min <= wage <= grid.wage_max
