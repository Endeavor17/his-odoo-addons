import secrets

from odoo import fields, models


class HisHrFirstLogin(models.TransientModel):
    """La fiche de premiere connexion, pour qui n'a pas de courriel.

    Le mot de passe est tire, pose sur le compte et rendu UNE fois dans le PDF :
    il n'est ecrit dans aucun champ."""

    _name = "his.hr.first.login"
    _description = "First Login Sheet"

    employee_ids = fields.Many2many("hr.employee", string="Employees", required=True)

    def action_print(self):
        lines = []
        for emp in self.employee_ids.sudo():
            user, _reason = emp._his_ensure_user()
            if not user:
                continue
            password = secrets.token_urlsafe(9)
            user.password = password
            lines.append(
                {
                    "name": emp.name,
                    "matricule": emp.matricule_institutionnel or "",
                    "login": user.login,
                    "password": password,
                }
            )
        return self.env.ref("his_hr_leave.action_report_first_login").report_action(self, data={"lines": lines})
