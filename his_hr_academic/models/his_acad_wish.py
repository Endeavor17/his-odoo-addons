from odoo import fields, models


class HisAcadWish(models.Model):
    """A module the applicant wishes to teach, in rank order (1 = first choice)."""

    _name = "his.acad.wish"
    _description = "Wished Module"
    _order = "applicant_id, sequence, id"

    applicant_id = fields.Many2one("hr.applicant", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(string="Rank", default=1)
    module_id = fields.Many2one("his.academic.module", string="Module", required=True, ondelete="restrict")

    _applicant_module_unique = models.Constraint(
        "UNIQUE(applicant_id, module_id)", "A module is wished only once by an applicant."
    )
