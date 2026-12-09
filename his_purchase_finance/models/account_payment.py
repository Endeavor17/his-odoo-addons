# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, fields, models
from odoo.exceptions import UserError

from .common import CASH_VAT_LIMIT


class AccountPayment(models.Model):
    _inherit = "account.payment"

    his_bank_reference = fields.Char(string="Cheque or Bank Reference", copy=False)

    def _his_is_supplier_payment(self):
        self.ensure_one()
        return self.payment_type == "outbound" and self.partner_type == "supplier"

    def _his_paid_bills(self):
        """Les factures que ce paiement regle.

        Seul un recordset pose par le serveur (l'assistant de paiement) est cru : un appel RPC
        ne peut transmettre qu'une liste d'identifiants, ignoree ici.
        """
        self.ensure_one()
        trusted = self.env.context.get("his_paid_bills")
        bills = trusted if isinstance(trusted, models.BaseModel) else self.env["account.move"]
        return (bills | self.invoice_ids).filtered(lambda m: m.is_purchase_document())

    def _his_check_payment_grid(self):
        """Grille du 2026-12-09 : seul le Responsable Finance paie par banque ; cosignature du Directeur ; paires."""
        Step = self.env["his.purchase.step"]
        if not Step._his_active():
            return
        # Les caisses Finance et Direction paient les petits fournisseurs en especes (procedure des
        # points de vente) ; au-dela de 1 000 000 DA les especes sont interdites (decret 15-153).
        if self.journal_id.type != "cash" and not self.env.user.has_group("his_purchase_finance.group_finance_head"):
            Step._his_raise_finance_head()
        trusted = self.env.context.get("his_paid_bills")
        trusted = trusted if isinstance(trusted, models.BaseModel) else self.env["account.move"]
        bills = self._his_paid_bills()
        # La facture entiere compte, et le paiement lui-meme : ni les acomptes ni un virement groupe n'y echappent.
        needs = self._his_needs_cosign(self.amount_company_currency_signed) or any(
            bill._his_needs_cosign(bill.amount_total_signed) for bill in bills
        )
        cosigned = bool(self.his_cosigned_by_id) or (bool(trusted) and all(bill.his_cosigned_by_id for bill in trusted))
        if needs and not cosigned:
            raise UserError(
                _(
                    "%s reaches the co-signature threshold: the executive director must co-sign it first.",
                    ", ".join((bills or self).mapped("display_name")),
                )
            )
        cosigners = self.his_cosigned_by_id | bills.his_cosigned_by_id
        if self.env.user in cosigners:
            raise UserError(_("You co-signed %s: another person posts the payment.", self.display_name))
        for bill in bills:
            Step._his_check("payment_posted", bill, cash=self.journal_id.type == "cash")
            Step._his_check_waived(bill, bill.his_cosigned_by_id or self.his_cosigned_by_id)

    def action_post(self):
        proof = self.env.context.get("his_payment_proof")
        supplier_payments = self.filtered(lambda p: p._his_is_supplier_payment())
        Attachment = self.env["ir.attachment"]
        for payment in self.filtered(lambda p: p._his_is_supplier_payment()):
            # Procedure 8.1 : on ne paie qu'un fournisseur au dossier valide.
            supplier = payment.partner_id.commercial_partner_id
            # decret 15-153 : un paiement saisi hors de la facture n'y echappe pas
            company_amount = payment.currency_id._convert(
                payment.amount, payment.company_currency_id, payment.company_id, payment.date or fields.Date.today()
            )
            if (
                payment.journal_id.type == "cash"
                and payment.company_currency_id.compare_amounts(company_amount, CASH_VAT_LIMIT) >= 0
            ):
                raise UserError(
                    _(
                        "A supplier payment of 1,000,000 DA or more goes by cheque or bank transfer, "
                        "not in cash (executive decree 15-153)."
                    )
                )
            if payment.company_id.his_finance_confirms and supplier and supplier.his_supplier_status != "validated":
                raise UserError(
                    _(
                        "The supplier file of %(supplier)s is not validated by Finance: it cannot be paid.",
                        supplier=supplier.name,
                    )
                )
            # En Community, aucun moyen de paiement n'exige de compte approuve
            # (_get_method_codes_needing_bank_account vide) : on bloque nous-memes
            # tout virement fournisseur vers des coordonnees non validees.
            if payment.partner_bank_id and not payment.partner_bank_id.allow_out_payment:
                raise UserError(
                    _(
                        "The bank account %(account)s of %(supplier)s has not been validated by Finance: "
                        "no payment can be sent to it.",
                        account=payment.partner_bank_id.display_name,
                        supplier=payment.partner_id.display_name,
                    )
                )
            # La loi et le dossier d'abord, la grille de delegation ensuite.
            payment._his_check_payment_grid()
            # « Paye » seulement avec la preuve jointe (procedure Finance, 8.3).
            if proof:
                Attachment.create(
                    {"name": proof[0], "datas": proof[1], "res_model": "account.payment", "res_id": payment.id}
                )
            if not Attachment.search_count([("res_model", "=", "account.payment"), ("res_id", "=", payment.id)]):
                raise UserError(_("Attach the payment proof to %s before posting it.", payment.display_name))
        res = super().action_post()
        Step = self.env["his.purchase.step"]
        for payment in supplier_payments:
            for bill in payment._his_paid_bills():
                Step._his_log("payment_posted", (payment, bill))
            if not payment._his_paid_bills():
                Step._his_log("payment_posted", payment)
        return res
