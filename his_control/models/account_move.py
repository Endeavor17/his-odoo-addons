# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _mail_get_operation_for_mail_message_operation(self, message_operation):
        """Le coeur laisse ecrire au fil d'une facture qui la lit : pas le controleur, dont le message partirait
        au fournisseur."""
        operations = super()._mail_get_operation_for_mail_message_operation(message_operation)
        if message_operation == "create" and self.env.user.has_group("his_control.group_controller"):
            return dict.fromkeys(operations, "write")
        return operations
