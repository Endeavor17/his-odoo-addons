from odoo import _, api, models
from odoo.exceptions import UserError

TEACHER_TYPES = ("enseignant", "employe")  # staff who teach are "employe" persons


def check_payee(person):
    """A pay line goes to a teacher: the field's domain only filters the list on screen."""
    for payee in person.sudo():
        if payee.type_personne not in TEACHER_TYPES:
            raise UserError(_("%(name)s is not a teacher.", name=payee.name))


def check_not_own_fee(person):
    """By the login's contact, or by the employee record: HR may have made the person before the login."""
    user = person.env.user
    employees = person.env["hr.employee"].sudo().with_context(active_test=False).search([("user_id", "=", user.id)])
    if person in employees.person_id or person.sudo().partner_id == user.partner_id:
        raise UserError(_("You cannot add a fee for yourself: another Faculty Affairs officer does it."))


class HisPerson(models.Model):
    _inherit = "his.person"

    @api.model
    def web_name_search(self, name, specification, domain=None, operator="ilike", limit=100):
        # Faculty Affairs name the teacher of an FLP row (R5-7), QA the teacher of a remark or a
        # mission (review 7.1 I2), without any read on persons. In
        # sudo, so only the names come back and the caller's domain and fields are ignored
        # (final review C1: a nested specification read salaries as superuser).
        user = self.env.user
        if self.env.context.get("his_acad_pick_teacher") and (
            user.has_group("his_hr_academic.group_acad_hr") or user.has_group("his_hr_academic.group_acad_quality")
        ):
            people = self.sudo().search(
                [("type_personne", "in", TEACHER_TYPES), ("active", "=", True), ("name", operator, name or "")],
                limit=min(int(limit or 100), 100),
            )
            return [{"id": p.id, "display_name": p.display_name} for p in people]
        return super().web_name_search(name, specification, domain=domain, operator=operator, limit=limit)
