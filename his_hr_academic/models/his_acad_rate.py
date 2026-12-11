from odoo import _, api, fields, models
from odoo.exceptions import UserError

FAMILIES = [
    ("in_presence", "In-presence"),
    ("flipped_content", "Flipped/Digital content (annex 01)"),
    ("flipped_inclass", "Flipped in-class (annex 02)"),
]


class HisAcadRate(models.Model):
    """Hourly rates of the HIS grids (spec section 10), seeded, kept by Faculty Affairs."""

    _name = "his.acad.rate"
    _description = "Teacher Hourly Rate"
    _order = "family, grade, domain"

    family = fields.Selection(FAMILIES, required=True)
    grade = fields.Selection("_selection_grade", required=True, default="any")
    domain = fields.Char(
        required=True,
        help="Department code (MI, SEGC, SHS, DSP, ST, EDU) for in-presence; "
        "module rate domain (sb, info, eco, law_edu) for Flipped/Digital.",
    )
    amount = fields.Float(string="DA per Hour", required=True)

    _family_grade_domain_unique = models.Constraint(
        "UNIQUE(family, grade, domain)", "This rate already exists for this grade and domain."
    )

    @api.model
    def _selection_grade(self):
        ranks = self.env["his.person"]._fields["rang_academique"]._description_selection(self.env)
        return [*ranks, ("any", _("Any grade"))]

    @api.model
    def _his_hourly_rate(self, family, grade, domain):
        """Exact grade first, else the "any" row; never a silent 0 DA."""
        Rate = self.sudo()
        for g in (grade, "any"):
            rate = Rate.search([("family", "=", family), ("grade", "=", g), ("domain", "=", domain)], limit=1)
            if g and domain and rate:
                return rate.amount
        raise UserError(
            _(
                "No hourly rate for %(family)s, grade %(grade)s, domain %(domain)s. "
                "Faculty Affairs adds it under Academic HR > Configuration > Hourly Rates.",
                family=family,
                grade=grade or "-",
                domain=domain or "-",
            )
        )
