# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Paiement fournisseur : les controles suivent le changement d'etat, pas un bouton.

Le coeur valide un paiement par plusieurs chemins (Confirmer, Valider, son ecriture
comptable) : tous passent par l'ecriture de l'etat du paiement ou de son ecriture.
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .common import CASH_VAT_LIMIT, is_finance
from .payment_cosign import PAYMENT_TERMS

POSTED = ("in_process", "paid")
# Ce qui ne change plus une fois le paiement valide.
FROZEN_TERMS = PAYMENT_TERMS | {"payment_method_line_id", "outstanding_account_id"}
# Pose dans le contexte une fois le paiement controle : un objet, qu'un appel RPC ne peut pas fournir.
CHECKED = object()


class AccountPayment(models.Model):
    _inherit = "account.payment"

    his_bank_reference = fields.Char(string="Cheque or Bank Reference", copy=False)

    def _his_is_supplier_payment(self):
        """De l'argent qui sort vers un fournisseur, meme saisi comme un remboursement client."""
        self.ensure_one()
        if self.payment_type != "outbound" or self.partner_type == "supplier":
            return self.payment_type == "outbound"
        # En superutilisateur (cloture de caisse), le type enregistre fait foi.
        return not self.env.su and (
            self.destination_account_id.account_type == "liability_payable"
            or self.partner_id._his_is_supplier()
            or self.partner_bank_id.partner_id._his_is_supplier()
        )

    def _his_is_posted(self):
        """L'argent est parti : son ecriture est validee, ou il n'en a pas et n'est plus un brouillon."""
        self.ensure_one()
        return self.move_id.state == "posted" if self.move_id else self.state in POSTED

    def _his_unposted(self):
        """Les paiements fournisseurs dont l'argent n'est pas encore parti."""
        return self.filtered(lambda p: p._his_is_supplier_payment() and not p._his_is_posted())

    def _his_company_amount(self):
        """Le montant en dinars : le taux du jour ou celui de son ecriture, le plus eleve des deux."""
        self.ensure_one()
        converted = self.currency_id._convert(
            self.amount, self.company_currency_id, self.company_id, self.date or fields.Date.today()
        )
        return max(converted, abs(self.amount_company_currency_signed))

    def _his_paid_bills(self):
        """Les factures que ce paiement regle.

        Seul un recordset pose par le serveur (l'assistant de paiement) est cru : un appel RPC
        ne peut transmettre qu'une liste d'identifiants, ignoree ici.
        """
        self.ensure_one()
        trusted = self.env.context.get("his_paid_bills")
        bills = trusted if isinstance(trusted, models.BaseModel) else self.env["account.move"]
        return (bills | self.invoice_ids).filtered(lambda m: m.is_purchase_document(include_receipts=True))

    def _his_check_payment_grid(self):
        """Grille du 2026-12-09 : seul le Responsable Finance paie par banque ; cosignature du Directeur ; paires."""
        Step = self.env["his.purchase.step"]
        if not Step._his_active(self):
            return
        if not is_finance(self.env):
            raise UserError(_("Only Finance pays a supplier."))
        # Les caisses Finance et Direction paient les petits fournisseurs en especes (procedure des
        # points de vente) ; au-dela de 1 000 000 DA les especes sont interdites (decret 15-153).
        if self.journal_id.type != "cash" and not self.env.user.has_group("his_purchase_finance.group_finance_head"):
            Step._his_raise_finance_head()
        trusted = self.env.context.get("his_paid_bills")
        trusted = trusted if isinstance(trusted, models.BaseModel) else self.env["account.move"]
        bills = self._his_paid_bills()
        # La facture entiere compte, et le paiement lui-meme : ni les acomptes ni un virement groupe n'y echappent.
        needs = self._his_needs_cosign(self._his_company_amount()) or any(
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

    def _his_check_post(self):
        Attachment = self.env["ir.attachment"]
        for payment in self:
            # Procedure 8.1 : on ne paie qu'un fournisseur au dossier valide.
            supplier = payment.partner_id.commercial_partner_id
            if not supplier and payment.company_id.his_finance_confirms:
                raise UserError(_("Choose the supplier of %s before posting it.", payment.display_name))
            # decret 15-153 : un paiement saisi hors de la facture n'y echappe pas
            if (
                payment.journal_id.type == "cash"
                and payment.company_currency_id.compare_amounts(payment._his_company_amount(), CASH_VAT_LIMIT) >= 0
            ):
                raise UserError(
                    _(
                        "A supplier payment of 1,000,000 DA or more goes by cheque or bank transfer, "
                        "not in cash (executive decree 15-153)."
                    )
                )
            if payment.company_id.his_finance_confirms and supplier.his_supplier_status != "validated":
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
            if payment.partner_bank_id and payment.partner_bank_id.partner_id.commercial_partner_id != supplier:
                raise UserError(
                    _(
                        "The bank account %(account)s does not belong to %(supplier)s.",
                        account=payment.partner_bank_id.display_name,
                        supplier=supplier.name,
                    )
                )
            # La loi et le dossier d'abord, la grille de delegation ensuite.
            payment._his_check_payment_grid()
            # « Paye » seulement avec la preuve jointe (procedure Finance, 8.3).
            if not Attachment.search_count([("res_model", "=", "account.payment"), ("res_id", "=", payment.id)]):
                raise UserError(_("Attach the payment proof to %s before posting it.", payment.display_name))

    def _his_check_entry(self):
        """L'ecriture d'un paiement, gardee en brouillon, se modifie a part : elle doit dire la meme chose que lui."""
        Journal = self.env["account.journal"].sudo().with_context(active_test=False)
        for payment in self:
            # Une caisse paie depuis son compte, pas depuis celui d'une banque.
            ok = (
                payment.payment_type != "outbound"
                or payment.journal_id.type != "cash"
                or payment.outstanding_account_id
                == (payment.payment_method_line_id.payment_account_id or payment._get_outstanding_account("outbound"))
            )
            if ok and payment.move_id:
                liquidity, counterpart, writeoff = payment._seek_for_lines()
                boxes = Journal.search([("type", "in", ("bank", "cash")), ("company_id", "=", payment.company_id.id)])
                money = boxes.default_account_id | boxes.outbound_payment_method_line_ids.payment_account_id
                ok = (
                    payment.move_id.journal_id == payment.journal_id
                    and liquidity.account_id == payment.outstanding_account_id
                    and not payment.currency_id.compare_amounts(
                        sum(liquidity.mapped("amount_currency")), payment.amount_signed
                    )
                    and counterpart.account_id == payment.destination_account_id
                    and counterpart.partner_id.commercial_partner_id == payment.partner_id.commercial_partner_id
                    # Un ecart se passe en charge ou en produit, jamais sur un compte de tresorerie.
                    and not any(a.account_type == "asset_cash" or a in money for a in writeoff.account_id)
                )
            if not ok:
                raise UserError(_("The journal entry of %s does not match the payment.", payment.display_name))

    def _his_log_posted(self):
        Step = self.env["his.purchase.step"]
        for payment in self:
            for bill in payment._his_paid_bills():
                Step._his_log("payment_posted", (payment, bill))
            if not payment._his_paid_bills():
                Step._his_log("payment_posted", payment)
            payment._his_tell_buyers()

    def _his_tell_buyers(self):
        """L'acheteur suit son fournisseur : il apprend sur la commande que la facture est payee."""
        self.ensure_one()
        bills = self._his_paid_bills().sudo()
        for order in bills.invoice_line_ids.purchase_line_id.order_id:
            buyers = order.his_sent_to_finance_by_id or order.user_id
            buyers = (buyers | order.company_id.his_purchase_officer_id) - self.env.user
            paid = bills.filtered(lambda b, order=order: order in b.invoice_line_ids.purchase_line_id.order_id)
            order._his_notify(
                buyers.filtered("active"), lambda r, payment=self, paid=paid: r._his_text_paid(payment, paid)
            )

    def _his_check_undo(self):
        """Qui peut valider un paiement peut l'annuler : sinon une facture payee redevient a payer."""
        Step = self.env["his.purchase.step"]
        for payment in self.filtered(lambda p: p._his_is_supplier_payment()) - self._his_unposted():
            if not Step._his_active(payment):
                continue
            if not is_finance(self.env):
                raise UserError(_("Only Finance pays a supplier."))
            if payment.journal_id.type != "cash" and not self.env.user.has_group(
                "his_purchase_finance.group_finance_head"
            ):
                Step._his_raise_finance_head()

    @api.model_create_multi
    def create(self, vals_list):
        payments = super().create(vals_list)
        # Sur le resultat : l'etat peut aussi venir d'un default_state du contexte. Un ecart a passer en
        # perte donne deja un paiement « en cours », mais son ecriture reste en brouillon : controlee ensuite.
        # Une ecriture choisie par l'appelant, au lieu de la sienne, ferait passer le paiement pour valide.
        if not self.env.su and payments.filtered(
            lambda p: (
                (p._his_is_supplier_payment() and p._his_is_posted())
                or (p.move_id and p.move_id.origin_payment_id != p)
            )
        ):
            raise UserError(_("A supplier payment is created as a draft and posted with Confirm."))
        return payments

    def _generate_journal_entry(self, write_off_line_vals=None, force_balance=None, line_ids=None):
        # Cree une ecriture en brouillon : le controle a lieu quand elle est validee.
        return super(AccountPayment, self.with_context(his_payment_checked=CHECKED))._generate_journal_entry(
            write_off_line_vals=write_off_line_vals, force_balance=force_balance, line_ids=line_ids
        )

    def write(self, vals):
        if self.env.context.get("his_payment_checked") is CHECKED:
            return super().write(vals)
        if not self.env.su:
            if "move_id" in vals:
                # Rattacher une ecriture existante ferait passer le paiement pour valide.
                raise UserError(_("A supplier payment is created as a draft and posted with Confirm."))
            if FROZEN_TERMS & set(vals):
                if vals.get("state") in POSTED:
                    raise UserError(_("Change the payment before posting it, not at the same time."))
                posted = self.filtered(lambda p: p._his_is_posted())
                if posted:
                    raise UserError(
                        _("%s is a posted payment: reset it to draft to change it.", posted[0].display_name)
                    )
        if "state" not in vals:
            return super().write(vals)
        if vals["state"] not in POSTED:
            self._his_check_undo()
            return super().write(vals)
        if not self.env.su:
            self.filtered(lambda p: not p._his_is_posted())._his_check_entry()
        posting = self._his_unposted()
        posting._his_check_post()
        res = super(AccountPayment, self.with_context(his_payment_checked=CHECKED)).write(vals)
        posting._his_log_posted()
        return res

    def action_post(self):
        proof = self.env.context.get("his_payment_proof")
        if proof:
            self.env["ir.attachment"].create(
                [
                    {"name": proof[0], "datas": proof[1], "res_model": "account.payment", "res_id": payment.id}
                    for payment in self._his_unposted()
                ]
            )
        return super().action_post()


class AccountMove(models.Model):
    _inherit = "account.move"

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        checked = self.env.su or self.env.context.get("his_payment_checked") is CHECKED
        if not checked and moves.origin_payment_id:
            raise UserError(_("The journal entry of a payment is made by the payment itself."))
        return moves

    def write(self, vals):
        """L'ecriture d'un paiement fournisseur se valide et s'annule avec les memes controles que lui."""
        if self.env.context.get("his_payment_checked") is CHECKED:
            return super().write(vals)
        if "origin_payment_id" in vals and not self.env.su:
            raise UserError(_("The journal entry of a payment is made by the payment itself."))
        if "state" not in vals:
            return super().write(vals)
        payments = self.filtered(lambda m: m.state != vals["state"]).origin_payment_id
        if vals["state"] != "posted":
            payments._his_check_undo()
            return super().write(vals)
        if self.env.su and payments.filtered(lambda p: p.payment_type == "outbound").move_id.filtered(
            lambda m: m.auto_post != "no"
        ):
            # Le cron de validation automatique agit en superutilisateur, hors de la grille.
            raise UserError(_("A supplier payment is posted with Confirm, never automatically."))
        if not self.env.su:
            payments.filtered(lambda p: not p._his_is_posted())._his_check_entry()
        posting = payments._his_unposted()
        posting._his_check_post()
        res = super().write(vals)
        posting._his_log_posted()
        return res
