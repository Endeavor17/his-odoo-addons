# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, models
from odoo.exceptions import UserError


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    def _his_check_till_line(self):
        """Les especes d'une caisse bougent par ses etapes (en sudo), jamais a la main."""
        if not self.env.su and self.sudo().pos_session_id:
            raise UserError(
                _(
                    "A till cash movement is never deleted or changed: Finance settles it on the hand over or the "
                    "discrepancy form."
                )
            )

    def write(self, vals):
        if {"amount", "pos_session_id", "journal_id", "date", "move_id"} & vals.keys():
            self._his_check_till_line()
        return super().write(vals)

    def unlink(self):
        self._his_check_till_line()
        return super().unlink()


class AccountMove(models.Model):
    _inherit = "account.move"

    def unlink(self):
        # L'ecriture d'un mouvement de caisse emporterait sa ligne avec elle.
        self.statement_line_id._his_check_till_line()
        return super().unlink()
