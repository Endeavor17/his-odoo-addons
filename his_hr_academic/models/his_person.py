from odoo import api, models

TEACHER_TYPES = ("enseignant", "employe")  # staff who teach are "employe" persons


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
