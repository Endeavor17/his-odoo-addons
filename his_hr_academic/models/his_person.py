from odoo import api, models
from odoo.fields import Domain


class HisPerson(models.Model):
    _inherit = "his.person"

    @api.model
    def web_name_search(self, name, specification, domain=None, operator="ilike", limit=100):
        # Faculty Affairs name the teacher of an FLP row (R5-7) without any read on persons:
        # teachers only, from that dialog only (review 5.6 I1: no group rule on his.person).
        if self.env.context.get("his_acad_pick_teacher") and self.env.user.has_group("his_hr_academic.group_acad_hr"):
            teachers = Domain.AND([domain or [], [("type_personne", "=", "enseignant"), ("active", "=", True)]])
            return super(HisPerson, self.sudo()).web_name_search(name, specification, teachers, operator, limit)
        return super().web_name_search(name, specification, domain=domain, operator=operator, limit=limit)
