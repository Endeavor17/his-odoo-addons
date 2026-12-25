from odoo import _, api, fields, models
from odoo.exceptions import UserError

TEACHER_TYPES = ("enseignant", "employe")  # staff who teach are "employe" persons


def check_payee(person):
    """A pay line goes to a teacher: the field's domain only filters the list on screen."""
    for payee in person.sudo():
        if payee.type_personne not in TEACHER_TYPES:
            raise UserError(_("%(name)s is not a teacher.", name=payee.name))


def own_persons(env):
    """By the login's contact, or by the employee record: HR may have made the person before the login."""
    employees = env["hr.employee"].sudo().with_context(active_test=False).search([("user_id", "=", env.uid)])
    return employees.person_id | env["his.person"].sudo().with_context(active_test=False).search(
        [("partner_id", "=", env.user.partner_id.id)]
    )


class HisPerson(models.Model):
    _inherit = "his.person"

    # Ce que HIS sait deja, propose dans le sondage de renouvellement (charge par script, sans ecran).
    his_acad_university_id = fields.Many2one("his.acad.university", string="Home University", ondelete="restrict")

    @api.model
    def web_name_search(self, name, specification, domain=None, operator="ilike", limit=100):
        # Faculty Affairs name the teacher of an FLP row (R5-7), the managers the teacher of a remark or a
        # mission (review 7.1 I2), without any read on persons. In
        # sudo, so only the names come back and the caller's domain and fields are ignored
        # (final review C1: a nested specification read salaries as superuser).
        user = self.env.user
        if self.env.context.get("his_acad_pick_teacher") and any(
            user.has_group(f"his_hr_academic.group_acad_{key}") for key in ("hr", "quality", "pfe")
        ):
            people = self.sudo().search(
                [("type_personne", "in", TEACHER_TYPES), ("active", "=", True), ("name", operator, name or "")],
                limit=min(int(limit or 100), 100),
            )
            return [{"id": p.id, "display_name": p.display_name} for p in people]
        return super().web_name_search(name, specification, domain=domain, operator=operator, limit=limit)
