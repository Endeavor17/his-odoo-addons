from odoo import fields, models


class HisAcadWish(models.Model):
    """A module an applicant (or a teacher renewing, R7-10) wishes to teach, in rank order
    (1 = first choice)."""

    _name = "his.acad.wish"
    _description = "Wished Module"
    _order = "applicant_id, renewal_id, sequence, id"

    applicant_id = fields.Many2one("hr.applicant", ondelete="cascade", index=True)
    renewal_id = fields.Many2one("his.acad.renewal", ondelete="cascade", index=True)
    sequence = fields.Integer(string="Rank", default=1)
    module_id = fields.Many2one("his.academic.module", string="Module", required=True, ondelete="restrict")

    _applicant_module_unique = models.Constraint(
        "UNIQUE(applicant_id, module_id)", "A module is wished only once by an applicant."
    )
    _renewal_module_unique = models.Constraint("UNIQUE(renewal_id, module_id)", "A module is wished only once.")
    _one_owner = models.Constraint(
        "CHECK((applicant_id IS NULL) != (renewal_id IS NULL))", "A wish belongs to an application or a renewal."
    )
