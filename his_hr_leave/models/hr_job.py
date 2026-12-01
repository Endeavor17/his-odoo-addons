from odoo import models


class HrJob(models.Model):
    _inherit = "hr.job"

    def _his_groupes_du_poste(self):
        # Le libre-service n'est pas un role de poste : chaque salarie l'a.
        return super()._his_groupes_du_poste() | self.env.ref("his_hr_leave.group_hr_employee")
