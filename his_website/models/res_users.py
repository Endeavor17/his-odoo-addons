from odoo import _, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import escape_psql


class ResUsers(models.Model):
    _inherit = "res.users"

    def _deactivate_portal_user(self, **post):
        # Le compte d'un enseignant porte ses contrats et attestations : seule HIS le ferme.
        raise UserError(_("Your account cannot be deleted from here. Ask HIS to close it."))

    def action_revoke_all_devices(self):
        if self.env.user.share:
            raise AccessError(_("Only HIS staff can log out all devices."))
        return super().action_revoke_all_devices()

    def _totp_try_setting(self, secret, code):
        # HIS tient la securite des comptes enseignants : un telephone perdu fermerait leur espace.
        if self.env.user.share:
            raise AccessError(_("HIS looks after the security of your account: only your password is changed here."))
        return super()._totp_try_setting(secret, code)

    def _get_login_domain(self, login):
        # Un telephone met une majuscule au debut, un copier-coller laisse une espace.
        return Domain("login", "=ilike", escape_psql((login or "").strip()))


class AuthPasskeyKeyCreate(models.TransientModel):
    _inherit = "auth.passkey.key.create"

    def make_key(self, registration=None):
        if self.env.user.share:
            raise AccessError(_("HIS looks after the security of your account: only your password is changed here."))
        return super().make_key(registration=registration)
