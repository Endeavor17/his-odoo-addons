from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    his_password_temporary = fields.Boolean(
        string="Password Given by HIS",
        copy=False,
        groups="base.group_system",
        help="The password was set by somebody else. A teacher is asked for their own at login.",
    )

    def _set_password(self):
        # Donne par HIS (personnel, script) : provisoire. Choisi par la personne, ou par le lien
        # « mot de passe oublie » (visiteur public) : definitif.
        by_his = self.env.user._is_internal()
        given = self.filtered(lambda u: by_his and u.password and u != self.env.user)
        result = super()._set_password()
        given.sudo().his_password_temporary = True
        (self - given).sudo().his_password_temporary = False
        return result
