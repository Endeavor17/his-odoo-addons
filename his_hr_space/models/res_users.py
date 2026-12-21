from odoo import api, fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    # une fois fait, on ne touche plus jamais a la page d'accueil de ce compte (choix d'un admin respecte)
    his_landing_done = fields.Boolean("Landing Page Set", copy=False, groups="base.group_system")

    @api.model
    def _update_last_login(self):
        res = super()._update_last_login()
        self._his_land_on_my_space()
        return res

    def _his_land_on_my_space(self):
        """My Space est la page d'arrivee du personnel (Directeur, 2026-12-21) : posee a la connexion, une seule fois,
        pour un compte interne lie a un employe, avec le groupe employe, sans page d'accueil choisie. Les enseignants
        (portail) gardent leur espace ; un compte sans employe garde la grille."""
        action = self.env.ref("his_hr_space.action_server_his_space", raise_if_not_found=False)
        if not action:
            return
        for user in self.sudo():
            if user.his_landing_done or user.share or not user.employee_ids:
                continue
            if not user.has_group("his_hr_leave.group_hr_employee"):
                continue
            vals = {"his_landing_done": True}
            if not user.action_id:
                vals["action_id"] = action.id
            user.write(vals)
