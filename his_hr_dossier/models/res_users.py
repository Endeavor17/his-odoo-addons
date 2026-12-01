from odoo import models


class ResUsers(models.Model):
    _inherit = "res.users"

    def _his_lang_env(self):
        """L'environnement dans la langue de cette personne : une tache qu'on
        lui assigne se lit dans sa langue, pas dans celle de qui la declenche
        (un navigateur anglais signait pour des RH francophones)."""
        self.ensure_one()
        return self.env(context=dict(self.env.context, lang=self.lang or self.env.lang))
