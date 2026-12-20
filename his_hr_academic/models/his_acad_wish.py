from odoo import _, api, fields, models
from odoo.exceptions import AccessError

YES_NO = [("yes", "Yes"), ("no", "No")]
WISH_LANGS = [
    ("ar", "Arabic"),
    ("fr", "French"),
    ("en", "English"),
    ("ar_en", "Arabic and English"),
    ("fr_en", "French and English"),
]
MAX_YEARS_TAUGHT = 10  # "10 ans ou plus" du formulaire


def wish_dicts(wishes):
    """Saved wishes shown again in a form."""
    return [
        {
            "module_id": w.module_id.id,
            "taught_before": w.taught_before,
            "in_specialty": w.in_specialty,
            "language": w.language,
            # Un voeu d'avant le formulaire v2 n'a pas de reponse : rien de choisi.
            "years_taught": w.years_taught if w.language else None,
        }
        for w in wishes.sorted("sequence")
    ]


class HisAcadWish(models.Model):
    """A module an applicant (or a teacher renewing, R7-10) wishes to teach, in rank order
    (1 = first choice)."""

    _name = "his.acad.wish"
    _description = "Wished Module"
    _order = "applicant_id, renewal_id, online, sequence, id"

    applicant_id = fields.Many2one("hr.applicant", ondelete="cascade", index=True)
    renewal_id = fields.Many2one("his.acad.renewal", ondelete="cascade", index=True)
    sequence = fields.Integer(string="Rank", default=1)
    module_id = fields.Many2one("his.academic.module", string="Module", required=True, ondelete="restrict")
    # Vide = question jamais posee (voeu importe ou d'avant le formulaire v2), pas « non ».
    taught_before = fields.Selection(YES_NO, string="Taught Before")
    in_specialty = fields.Selection(YES_NO, string="In the Specialization")
    language = fields.Selection(WISH_LANGS, string="Teaching Language")
    years_taught = fields.Integer(string="Years Teaching It", help="10 means 10 years or more.")
    online = fields.Boolean(string="Online (Campus+)")

    _applicant_module_unique = models.Constraint(
        "UNIQUE(applicant_id, module_id)", "A module is wished only once by an applicant."
    )
    _renewal_module_unique = models.Constraint("UNIQUE(renewal_id, module_id)", "A module is wished only once.")
    _one_owner = models.Constraint(
        "CHECK((applicant_id IS NULL) != (renewal_id IS NULL))", "A wish belongs to an application or a renewal."
    )

    @api.model
    def _his_clean(self, wishes, limit, online=False):
        """The ranked (0, 0, vals) commands of the form's wishes, or None when the list is empty,
        too long, repeats a module, names an inactive module or misses a detail."""
        if not wishes or len(wishes) > limit:
            return None
        ids = [w.get("module_id") for w in wishes]
        if len(set(ids)) != len(ids) or not all(isinstance(i, int) and i > 0 for i in ids):
            return None
        Module = self.env["his.academic.module"].sudo().with_context(active_test=True)
        if len(Module.search([("id", "in", ids)])) != len(ids):
            return None
        yes_no, langs = dict(YES_NO), dict(WISH_LANGS)
        lines = []
        for rank, w in enumerate(wishes, 1):
            years = w.get("years_taught")
            if (
                w.get("taught_before") not in yes_no
                or w.get("in_specialty") not in yes_no
                or w.get("language") not in langs
                or not isinstance(years, int)
                or not 0 <= years <= MAX_YEARS_TAUGHT
            ):
                return None
            lines.append(
                (
                    0,
                    0,
                    {
                        "sequence": rank,
                        "module_id": w["module_id"],
                        "taught_before": w["taught_before"],
                        "in_specialty": w["in_specialty"],
                        "language": w["language"],
                        "years_taught": years,
                        "online": online,
                    },
                )
            )
        return lines

    def _his_check_renewal_wish(self, vals_list=()):
        # A renewal's answer is the teacher's: it changes only through the portal (sudo) (final
        # review I4).
        if self.env.su:
            return
        if self.filtered("renewal_id") or any(vals.get("renewal_id") for vals in vals_list):
            raise AccessError(_("The teacher's answer changes only in the teacher's portal."))

    @api.model_create_multi
    def create(self, vals_list):
        self._his_check_renewal_wish(vals_list)
        return super().create(vals_list)

    def write(self, vals):
        self._his_check_renewal_wish([vals])
        return super().write(vals)

    def unlink(self):
        self._his_check_renewal_wish()
        return super().unlink()
