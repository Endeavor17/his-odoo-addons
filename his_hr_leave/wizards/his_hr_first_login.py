import secrets

from odoo import _, fields, models
from odoo.exceptions import UserError


class HisHrFirstLogin(models.TransientModel):
    """La fiche de premiere connexion, pour qui n'a pas de courriel.

    Le mot de passe est tire, pose sur le compte et rendu UNE fois dans le PDF :
    il n'est ecrit dans aucun champ."""

    _name = "his.hr.first.login"
    _description = "First Login Sheet"

    employee_ids = fields.Many2many("hr.employee", string="Employees", required=True)

    def _his_allowed_groups(self):
        base = self.env.ref("base.group_user") | self.env.ref("his_hr_leave.group_hr_employee")
        return base | base.all_implied_ids

    def _his_not_eligible(self):
        """Comptes qu'une fiche papier ne doit jamais reprendre : deja utilises,
        ou porteurs d'un droit au-dela du libre-service (prise de controle)."""
        allowed = self._his_allowed_groups()
        names = []
        for emp in self.employee_ids.sudo():
            user = emp.user_id
            if user and (user.login_date or user.all_group_ids - allowed):
                names.append(emp.name)
        return names

    def action_print(self):
        refused = self._his_not_eligible()
        if refused:
            raise UserError(
                _(
                    "No paper sheet for accounts already used or carrying roles (they reset their own password): %s",
                    ", ".join(refused),
                )
            )
        lines = []
        allowed = self._his_allowed_groups()
        for emp in self.employee_ids.sudo():
            user, _reason = emp._his_ensure_user()
            if not user:
                continue
            # Le compte cree a pris les roles de son poste : pas de mot de passe sur papier
            # (l'erreur annule aussi les comptes crees par ce clic).
            if user.all_group_ids - allowed:
                raise UserError(
                    _("No paper sheet for an account carrying roles: %s. It resets its own password.", emp.name)
                )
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
