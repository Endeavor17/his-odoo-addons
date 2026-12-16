from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

FAMILIES = [
    ("in_presence", "In-presence"),
    ("flipped_content", "Flipped/Digital content (annex 01)"),
    ("flipped_inclass", "Flipped in-class (annex 02)"),
]


# In-presence pay follows the teacher's department; Flipped/Digital the module's rate domain.
DOMAINS = {
    "in_presence": ("MI", "SEGC", "SHS", "DSP", "ST", "EDU"),
    "flipped_content": ("sb", "info", "eco", "law_edu"),
    "flipped_inclass": ("sb", "info", "eco", "law_edu"),
}


class HisAcadRate(models.Model):
    """Hourly rates of the HIS grids (spec section 10), seeded, kept by Faculty Affairs."""

    _name = "his.acad.rate"
    _description = "Teacher Hourly Rate"
    _order = "family, grade, domain"

    family = fields.Selection(FAMILIES, required=True)
    grade = fields.Selection("_selection_grade", required=True)
    domain = fields.Char(
        required=True,
        help="Department code (MI, SEGC, SHS, DSP, ST, EDU) for in-presence; "
        "module rate domain (sb, info, eco, law_edu) for Flipped/Digital.",
    )
    amount = fields.Float(string="DA per Hour", required=True, aggregator=None)

    _amount_positive = models.Constraint("CHECK(amount > 0)", "An hourly rate is more than 0 DA.")
    _family_grade_domain_unique = models.Constraint(
        "UNIQUE(family, grade, domain)", "This rate already exists for this grade and domain."
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if isinstance(vals.get("domain"), str):
                vals["domain"] = vals["domain"].strip()
        rates = super().create(vals_list)
        self.env["his.acad.step"]._his_log_rate(rates, "Rate added", ("family", "grade", "domain", "amount"))
        return rates

    def write(self, vals):
        if isinstance(vals.get("domain"), str):
            vals = {**vals, "domain": vals["domain"].strip()}
        with self.env["his.acad.step"]._his_log_rate_change(self, vals):
            return super().write(vals)

    def unlink(self):
        self.env["his.acad.step"]._his_log_rate(self, "Rate removed", ("family", "grade", "domain", "amount"))
        return super().unlink()

    @api.constrains("family", "domain")
    def _check_domain(self):
        for rate in self:
            allowed = DOMAINS[rate.family]
            if rate.domain not in allowed:
                raise ValidationError(
                    _("For this family the domain is one of: %(allowed)s.", allowed=", ".join(allowed))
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
