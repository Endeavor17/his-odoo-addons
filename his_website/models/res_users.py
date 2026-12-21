from odoo import _, models
from odoo.exceptions import AccessError, UserError


class ResUsers(models.Model):
    _inherit = "res.users"

    def _deactivate_portal_user(self, **post):
        # Le compte d'un enseignant porte ses contrats et attestations : seule HIS le ferme.
        raise UserError(_("Your account cannot be deleted from here. Ask HIS to close it."))

    def action_revoke_all_devices(self):
        if self.env.user.share:
            raise AccessError(_("Only HIS staff can log out all devices."))
        return super().action_revoke_all_devices()
