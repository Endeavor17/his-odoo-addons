import logging

from odoo import _, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    def _his_ensure_user(self):
        """Le compte du salarie : identifiant = courriel pro, sinon matricule.

        Rend (utilisateur, False) ou (vide, motif). Un salarie qui a deja un
        compte le garde, sans motif."""
        self.ensure_one()
        emp = self.sudo()
        Users = self.env["res.users"].sudo()
        if emp.user_id:
            return emp.user_id, False
        login = (emp.work_email or emp.matricule_institutionnel or "").strip()
        if not login:
            return Users, "no email and no matricule"
        if Users.with_context(active_test=False).search_count([("login", "=", login)]):
            return Users, "login %s already used" % login
        user = Users.with_context(no_reset_password=True).create(
            {
                "name": emp.name,
                "login": login,
                "email": emp.work_email or False,
                "company_id": emp.company_id.id,
                "company_ids": [(6, 0, emp.company_id.ids)],
                "group_ids": [(6, 0, self.env.ref("base.group_user").ids)],
            }
        )
        emp.user_id = user
        if emp.work_email:
            try:
                user.action_reset_password()
            except Exception:  # pylint: disable=broad-exception-caught
                # Pas de serveur de courriel : le compte reste, la fiche papier prend le relais.
                _logger.warning("Invitation not sent to %s", login, exc_info=True)
        return user, False

    def action_his_create_users(self):
        # Cree des comptes en sudo : reserve a l'Administration RH.
        if not self.env.user.has_group("his_hr_dossier.group_hr_admin"):
            raise AccessError(_("Only HR Administration creates employee accounts."))
        created, skipped = 0, []
        for emp in self:
            had = emp.sudo().user_id
            user, reason = emp._his_ensure_user()
            if reason:
                skipped.append("%s: %s" % (emp.name, reason))
            elif user and not had:
                created += 1
        message = _("%(count)s account(s) created.", count=created)
        if skipped:
            message += "\n" + _("Skipped:") + "\n" + "\n".join(skipped)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"title": _("Employee accounts"), "message": message, "sticky": bool(skipped)},
        }
