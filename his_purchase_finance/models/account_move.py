# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Rapprochement commande / reception / facture (decision 6 du 2026-11-22).

Community n'a pas de rapprochement a 3 : on compare chaque ligne de facture a
sa ligne de commande, sans tolerance. Non conforme -> « En reserve », avec
la liste des ecarts, et le paiement bloque (payment_state « blocked » du
coeur, que l'enregistrement d'un paiement refuse). La Finance relance la
verification, libere avec un motif ecrit, ou refuse.
Une facture sans commande est mise en reserve : la Finance la libere avec un
motif (loyer, electricite...). Un acompte aussi : la liberation vaut
autorisation (complement du 2026-11-24).
"""

from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .common import is_finance
from .his_purchase_step import COUNTED

CHECK_FIELDS = {"his_check_state", "his_check_reason", "his_first_check_done", "his_first_check_clean"}
HELD = ("waiting", "reserve", "refused")
VENDOR_TYPES = ("in_invoice", "in_refund", "in_receipt")
# Poses dans le contexte par _post et par le lettrage controle : des objets, qu'un appel RPC ne peut pas fournir.
POSTING = object()
SETTLING = object()
# Ce qui fait le montant d'une facture ; son compte de charge, lui, se corrige encore.
AMOUNT_FIELDS = {
    "price_unit",
    "quantity",
    "discount",
    "product_id",
    "product_uom_id",
    "tax_ids",
    "display_type",
    "currency_id",
    "debit",
    "credit",
    "balance",
    "amount_currency",
    "move_id",
    "reconciled",
    "amount_residual",
    "amount_residual_currency",
}
# Calcules et enregistres : les ecrire a la main ferait passer une facture pour payee.
STORED_TOTALS = {
    "amount_untaxed",
    "amount_tax",
    "amount_total",
    "amount_residual",
    "amount_untaxed_signed",
    "amount_tax_signed",
    "amount_total_signed",
    "amount_total_in_currency_signed",
    "amount_residual_signed",
}
PARTIAL_TERMS = {"debit_move_id", "credit_move_id", "amount", "debit_amount_currency", "credit_amount_currency"}
CHECK_STATES = [
    ("waiting", "Waiting"),
    ("reserve", "On Hold"),
    ("validated", "Validated"),
    ("refused", "Refused"),
]


ORIGINAL_FIELDS = {"his_original_state", "his_original_received_on", "his_original_holder_id", "his_original_note"}


class AccountMove(models.Model):
    _inherit = "account.move"

    his_check_state = fields.Selection(
        CHECK_STATES, string="Finance Check", readonly=True, copy=False, tracking=True, index="btree_not_null"
    )
    his_check_reason = fields.Text(string="Finance Check Reason", readonly=True, copy=False)
    his_first_check_done = fields.Boolean(readonly=True, copy=False)
    # Procedure 7.3 : l'original papier, son detenteur et sa conformite au scan.
    his_original_state = fields.Selection(
        [
            ("missing", "Not Received"),
            ("compliant", "Received, Matches the Scan"),
            ("not_compliant", "Received, Differs"),
        ],
        string="Paper Original",
        default="missing",
        tracking=True,
        copy=False,
    )
    his_original_received_on = fields.Date(string="Original Received On", copy=False)
    his_original_holder_id = fields.Many2one("res.users", string="Original Held By", copy=False)
    his_original_note = fields.Char(string="Original Note", copy=False)
    his_first_check_clean = fields.Boolean(
        string="Compliant at First Check", readonly=True, copy=False, help="For the monthly indicator."
    )

    def _his_vendor_moves(self):
        return self.filtered(lambda m: m.move_type in VENDOR_TYPES and m.company_id.his_finance_confirms)

    def _his_check_bill_actor(self):
        """La Finance seule tient les factures fournisseurs (2026-12-16) ; la facturation garde celles des clients."""
        if not is_finance(self.env) and self._his_vendor_moves():
            raise UserError(_("Only Finance records, changes, posts, cancels or deletes a vendor bill."))

    def _his_check_kind(self, move_type):
        """Une facture fournisseur le reste : sous un autre type, elle se reglerait sans controle."""
        for move in self.filtered(lambda m: m.move_type != move_type and m.company_id.his_finance_confirms):
            was, becomes = move.move_type in VENDOR_TYPES, move_type in VENDOR_TYPES
            if becomes and is_finance(self.env) and move.state == "draft" and not move.line_ids:
                continue  # une facture importee commence par une ecriture vide
            if was != becomes or (was and move.state != "draft"):
                if not is_finance(self.env):
                    raise UserError(_("Only Finance records, changes, posts, cancels or deletes a vendor bill."))
                raise UserError(_("%s keeps its type: cancel it and enter another document.", move.display_name))

    def _his_is_held(self):
        """Ne se regle pas encore : en reserve, refusee, en brouillon ou en train d'etre validee."""
        self.ensure_one()
        if self.his_check_state in HELD:
            return True
        open_check = self.state != "posted" or self.env.context.get("his_posting") is POSTING
        return open_check and not self.his_check_state and self._his_is_checked_bill()

    def _his_is_checked_bill(self):
        self.ensure_one()
        if self.move_type in ("in_invoice", "in_receipt") and self.company_id.his_finance_confirms:
            return True
        return self.move_type in ("in_invoice", "in_refund") and bool(self.invoice_line_ids.purchase_line_id)

    def _his_header_mismatches(self, order):
        """Fournisseur et conditions de paiement de la facture contre la commande."""
        issues = []
        supplier = order.partner_id.commercial_partner_id
        if self.commercial_partner_id != supplier:
            issues.append(
                _(
                    "%(order)s was placed with %(supplier)s, but this bill is from %(billed)s.",
                    order=order.name,
                    supplier=supplier.name,
                    billed=self.commercial_partner_id.name,
                )
            )
        if order.payment_term_id and self.invoice_payment_term_id != order.payment_term_id:
            issues.append(
                _(
                    "%(order)s: payment terms %(ordered)s, billed %(billed)s.",
                    order=order.name,
                    ordered=order.payment_term_id.name,
                    billed=self.invoice_payment_term_id.name or _("none"),
                )
            )
        return issues

    def _his_order_mismatches(self, order):
        """Ecarts propres a une commande liee (les anomalies ouvertes s'y ajoutent)."""
        return []

    def _his_mismatches(self):
        """Les ecarts de la facture avec ses commandes et receptions ; vide si conforme."""
        self.ensure_one()
        issues = []
        if self.move_type == "in_receipt":
            # La commande ne compte pas un recu d'achat comme facture.
            return [_("Purchase receipt: Finance must release it with a reason.")]
        product_lines = self.invoice_line_ids.filtered(lambda line: line.display_type == "product")
        if not product_lines.purchase_line_id:
            return [_("No purchase order: Finance must release this bill with a reason.")]
        for line in product_lines:
            pol = line.purchase_line_id
            label = line.product_id.display_name or line.name
            if not pol:
                issues.append(_("%s is not on the purchase order.", label))
                continue
            order = pol.order_id
            if pol.is_downpayment:
                # La deduction de l'acompte sur la facture finale (quantite
                # negative) a deja ete autorisee : seul l'acompte lui-meme l'est.
                if self.move_type == "in_invoice" and line.quantity > 0:
                    issues.append(_("Down payment on %s: needs Finance's authorisation.", order.name))
                continue
            if line.currency_id != order.currency_id:
                issues.append(
                    _(
                        "%(line)s: invoiced in %(currency)s, ordered in another currency.",
                        line=label,
                        currency=line.currency_id.name,
                    )
                )
                continue
            # Prix net dans l'unite de la commande : 12 unites a 100 = 1 carton a 1 200.
            billed = line.product_uom_id._compute_price(
                line.price_unit * (1 - (line.discount or 0.0) / 100), pol.product_uom_id
            )
            ordered = pol.price_unit * (1 - (pol.discount or 0.0) / 100)
            if order.currency_id.compare_amounts(billed, ordered):
                issues.append(
                    _(
                        "%(line)s: invoiced at %(billed)s, ordered at %(ordered)s.",
                        line=label,
                        billed=order.currency_id.format(billed),
                        ordered=order.currency_id.format(ordered),
                    )
                )
            if line.tax_ids != pol.tax_ids:
                issues.append(_("%s: taxes differ from the purchase order.", label))
            if self.move_type != "in_invoice":
                continue
            if pol.product_id.type == "service" and not order.his_service_done_on:
                issues.append(
                    _("%(line)s: the service on %(order)s has not been confirmed done.", line=label, order=order.name)
                )
            elif pol.product_uom_id.compare(pol.qty_invoiced, pol.qty_received) > 0:
                issues.append(
                    _(
                        "%(line)s: %(invoiced)s %(uom)s invoiced so far, %(received)s received.",
                        line=label,
                        invoiced=pol.qty_invoiced,
                        received=pol.qty_received,
                        uom=pol.product_uom_id.name,
                    )
                )
        for order in product_lines.purchase_line_id.order_id:
            if self.move_type != "in_refund":
                # L'argent qui revient ne se bloque pas ; l'assistant d'avoir
                # vide d'ailleurs les conditions de paiement.
                issues.extend(self._his_header_mismatches(order))
            issues.extend(self._his_order_mismatches(order))
        return issues

    def _his_was_checked(self):
        """Une personne de la Finance a deja controle cette facture."""
        domain = [("move_id", "=", self.id), ("step", "=", "bill_checked"), ("decision", "in", COUNTED)]
        return bool(self.env["his.purchase.step"].sudo().search_count(domain, limit=1))

    def _his_run_check(self, by_finance=False):
        for move in self.filtered(lambda m: m.state == "posted" and m._his_is_checked_bill()):
            issues = move._his_mismatches()
            if (
                move.auto_post != "no"
                and not by_finance
                and (move.his_check_state in (False, "waiting") or not move._his_was_checked())
            ):
                issues.append(_("Posted automatically: Finance must check it."))
            vals = {
                "his_check_state": "reserve" if issues else "validated",
                "his_check_reason": "\n".join(issues) or False,
            }
            if not move.his_first_check_done:
                vals.update(his_first_check_done=True, his_first_check_clean=not issues)
            move.sudo().write(vals)
            move._his_sync_payment_block()
            if issues:
                move.message_post(
                    body=Markup("%s<ul>%s</ul>")
                    % (
                        _("Put on hold by the purchase order check:"),
                        Markup("").join(Markup("<li>%s</li>") % i for i in issues),
                    )
                )

    def _his_sync_payment_block(self):
        for move in self.sudo():
            if move.his_check_state == "validated":
                if move.payment_state == "blocked":
                    move.payment_state = "not_paid"
                    self.env.add_to_compute(move._fields["payment_state"], move)
            elif move.payment_state not in ("paid", "in_payment", "reversed", "blocked"):
                move.payment_state = "blocked"

    def _post(self, soft=True):
        # Valider une facture que le controle accepte, c'est la controler :
        # interdit a qui a monte, valide ou recu la commande.
        Step = self.env["his.purchase.step"]
        self._his_check_bill_actor()
        bills = self.filtered(lambda m: m._his_is_checked_bill())
        for bill in bills:
            Step._his_check("bill_checked", bill)
        posted = super(AccountMove, self.with_context(his_posting=POSTING))._post(soft).with_env(self.env)
        posted._his_run_check(by_finance=not self.env.su and is_finance(self.env))
        for bill in (posted & bills).filtered(lambda m: m.his_check_state == "validated"):
            Step._his_log("bill_checked", bill)
        return posted

    def button_draft(self):
        self._his_check_bill_actor()
        res = super().button_draft()
        self.filtered("his_check_state").sudo().write({"his_check_state": "waiting", "his_check_reason": False})
        return res

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        moves._his_check_bill_actor()
        # Sur le resultat : ces valeurs peuvent aussi venir d'un default_* du contexte.
        if not self.env.su and moves.filtered(
            lambda m: any(m[f] for f in CHECK_FIELDS) or (m.move_type in VENDOR_TYPES and m.state != "draft")
        ):
            raise UserError(_("The purchase order check is set by Finance decisions only."))
        return moves

    def unlink(self):
        self._his_check_bill_actor()
        return super().unlink()

    def write(self, vals):
        if ORIGINAL_FIELDS & set(vals) and not is_finance(self.env):
            # procedure 7.3 : la Finance trace l'original papier
            raise AccessError(_("Only Finance records the paper original of a bill."))
        if not self.env.su and any(not name.startswith(("message_", "activity_")) for name in vals):
            vendor = self._his_vendor_moves()
            vendor._his_check_bill_actor()
            if vendor and self.env.context.get("skip_readonly_check"):
                # Cette cle du coeur, reservee aux releves bancaires, rouvrirait une facture validee.
                self = self.with_context(skip_readonly_check=False)
            if STORED_TOTALS & set(vals) and vendor:
                raise UserError(_("The totals of a vendor bill come from its lines."))
            if "move_type" in vals:
                self._his_check_kind(vals["move_type"])
            if (
                vals.get("state") == "posted"
                and self.env.context.get("his_posting") is not POSTING
                and vendor.filtered(lambda m: m.state != "posted" and m._his_is_checked_bill())
            ):
                raise UserError(_("A vendor bill is posted with Confirm, which checks it."))
        # « readonly » n'arrete pas un appel RPC : seul le code (en sudo) decide.
        if CHECK_FIELDS & set(vals) and not self.env.su:
            raise UserError(_("The purchase order check is set by Finance decisions only."))
        return super().write(vals)

    def action_toggle_block_payment(self):
        # Le deblocage du coeur rendrait payable une facture en reserve sans
        # motif ecrit : la Finance passe par « Liberer ».
        if self.filtered(lambda m: m.his_check_state in HELD):
            raise UserError(_("This bill is held by the purchase order check: Finance releases it with a reason."))
        return super().action_toggle_block_payment()

    # ------------------------------------------------------------------
    # Decisions de la Finance
    # ------------------------------------------------------------------

    def _his_is_loosely_linked(self):
        """Une ligne sans commande, ou liee a l'achat d'un autre article : celle d'une commande ouverte, peut-etre."""
        # shortcut: le meme article lie a la mauvaise commande passe ; comparer aussi les dates si le cas se presente.
        lines = self.invoice_line_ids.filtered(lambda line: line.display_type == "product")
        return any(
            not line.purchase_line_id
            or (not line.purchase_line_id.is_downpayment and line.product_id != line.purchase_line_id.product_id)
            for line in lines
        )

    def _his_open_orders(self):
        self.ensure_one()
        return (
            self.env["purchase.order"]
            .sudo()
            .search(
                [
                    ("partner_id", "child_of", self.commercial_partner_id.id),
                    ("company_id", "=", self.company_id.id),
                    ("state", "=", "purchase"),
                    ("invoice_status", "!=", "invoiced"),
                ]
            )
            .with_env(self.env)
        )

    def _his_check_finance(self):
        if not is_finance(self.env):
            raise UserError(_("Only Finance can decide on a vendor bill check."))

    def action_his_check_again(self):
        self._his_check_finance()
        Step = self.env["his.purchase.step"]
        for move in self:
            Step._his_check("bill_checked", move)
        self._his_run_check(by_finance=True)
        for move in self.filtered(lambda m: m.his_check_state == "validated"):
            Step._his_log("bill_checked", move)
        return True

    def _his_action_decision(self, decision):
        self.ensure_one()
        self._his_check_finance()
        return {
            "type": "ir.actions.act_window",
            "name": _("Release Bill") if decision == "release" else _("Refuse Bill"),
            "res_model": "his.bill.decision",
            "view_mode": "form",
            "target": "new",
            "context": {"default_move_id": self.id, "default_decision": decision},
        }

    def action_open_release(self):
        return self._his_action_decision("release")

    def action_open_refuse(self):
        return self._his_action_decision("refuse")

    def _his_decide(self, decision, reason):
        self._his_check_finance()
        Step = self.env["his.purchase.step"]
        for move in self:
            if move.state != "posted" or not move.his_check_state:
                raise UserError(_("%s is not a checked vendor bill.", move.name))
            if decision == "release":  # refuser protege : jamais bloque
                Step._his_check("bill_checked", move)
                if move._his_is_loosely_linked():
                    for order in move._his_open_orders():
                        Step._his_check("bill_checked", order)
            if decision == "release":
                body = _("Released by %(user)s despite the check: %(reason)s", user=self.env.user.name, reason=reason)
                move.sudo().write({"his_check_state": "validated", "his_check_reason": body})
            else:
                body = _("Refused by %(user)s: %(reason)s", user=self.env.user.name, reason=reason)
                move.sudo().write({"his_check_state": "refused", "his_check_reason": body})
            move._his_sync_payment_block()
            move.message_post(body=body)
            decision_code = "released" if decision == "release" else "rejected"
            Step._his_log("bill_checked", move, decision=decision_code, reason=reason)


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    @staticmethod
    def _his_flatten(plan):
        lines = []
        for item in plan:
            lines.extend(AccountMoveLine._his_flatten(item) if isinstance(item, (list, tuple)) else [item])
        return lines

    def _reconcile_plan(self, reconciliation_plan):
        if self.env.context.get("his_settling") is SETTLING:
            return super()._reconcile_plan(reconciliation_plan)
        lines = self.browse()
        for item in self._his_flatten(reconciliation_plan):
            lines |= item
        lines._his_check_matching()
        # Les rapprochements que le coeur cree ensuite, ecart de change compris, sont deja controles.
        settling = {"his_settling": SETTLING}
        return super(AccountMoveLine, self.with_context(**settling))._reconcile_plan(
            self._his_plan_with(reconciliation_plan, settling)
        )

    def _his_check_matching(self):
        """Lettrer le compte fournisseur d'une facture la regle : elle doit etre controlee, et le reglement permis.

        Le reste (solder une charge a payer, par exemple) n'est pas un reglement.
        """
        lines = self.filtered(lambda line: line.account_id.account_type == "liability_payable")
        held = lines.move_id.filtered(lambda m: m._his_is_held())
        if held and lines.move_id.filtered(lambda m: m.move_type not in VENDOR_TYPES):
            raise UserError(
                _(
                    "%s is held by the purchase order check: Finance must validate or release it first.",
                    held[0].display_name,
                )
            )
        # Lettrer a la main un paiement poste sans facture ne contourne ni la cosignature
        # ni la separation des taches : on juge la personne qui a poste le paiement.
        if self.env["his.purchase.step"]._his_active(lines):
            self._his_check_settlement(lines)

    @staticmethod
    def _his_plan_with(plan, context):
        return [
            AccountMoveLine._his_plan_with(item, context)
            if isinstance(item, (list, tuple))
            else item.with_context(**context)
            for item in plan
        ]

    def _his_check_settlement(self, lines):
        Step = self.env["his.purchase.step"]
        bills = lines.move_id.filtered(lambda m: m.move_type in VENDOR_TYPES and m.state == "posted")
        payments = lines.move_id.origin_payment_id.filtered(lambda p: p._his_is_supplier_payment())
        self._his_check_manual_settlement(
            bills.filtered(lambda m: m.move_type != "in_refund"), lines.move_id - bills - payments.move_id
        )
        for payment in payments:
            if bills and not payment._his_is_posted():
                raise UserError(_("Confirm the payment %s before matching it to a bill.", payment.display_name))
            posted = Step.sudo().search([("payment_id", "=", payment.id), ("step", "=", "payment_posted")], limit=1)
            if not posted:
                continue  # poste avant la grille, ou par le systeme
            poster = posted.user_id
            for bill in bills:
                if bill._his_needs_cosign(bill.amount_total_signed) and not (
                    bill.his_cosigned_by_id or payment.his_cosigned_by_id
                ):
                    raise UserError(
                        _(
                            "%s reaches the co-signature threshold: the executive director must co-sign it first.",
                            bill.display_name,
                        )
                    )
                if poster in (bill.his_cosigned_by_id | payment.his_cosigned_by_id):
                    raise UserError(_("You co-signed %s: another person posts the payment.", bill.display_name))
                Step._his_check("payment_posted", bill, user=poster, cash=payment.journal_id.type == "cash")
                Step._his_check_waived(bill, bill.his_cosigned_by_id or payment.his_cosigned_by_id, user=poster)

    def _his_check_manual_settlement(self, bills, entries):
        """Une ecriture qui solde une facture la paie : memes regles que le paiement, pour qui la lettre."""
        Step = self.env["his.purchase.step"]
        bills = bills.filtered("company_id.his_finance_confirms")
        if not bills or not entries:
            return
        if not self.env.user.has_group("his_purchase_finance.group_finance_head"):
            Step._his_raise_finance_head()
        for bill in bills:
            if bill._his_needs_cosign(bill.amount_total_signed) and not bill.his_cosigned_by_id:
                raise UserError(
                    _(
                        "%s reaches the co-signature threshold: the executive director must co-sign it first.",
                        bill.display_name,
                    )
                )
            if self.env.user == bill.his_cosigned_by_id:
                raise UserError(_("You co-signed %s: another person posts the payment.", bill.display_name))
            Step._his_check("payment_posted", bill)
            Step._his_check_waived(bill, bill.his_cosigned_by_id)
            names = ", ".join(entries.mapped("display_name"))
            Step._his_log("payment_posted", bill, reason=_("Settled by the journal entry %s", names))

    def _his_check_bill_lines(self):
        """Le contenu d'une facture : la Finance seule, et plus rien une fois validee."""
        if self.env.su:
            return
        vendor = self.move_id._his_vendor_moves()
        vendor._his_check_bill_actor()
        if vendor.filtered(lambda m: m.state == "posted"):
            raise UserError(_("%s is posted: reset it to draft to change its lines.", vendor[0].display_name))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._his_check_bill_lines()
        return lines

    def write(self, vals):
        if not self.env.su:
            Move = self.env["account.move"]
            vendor = self.filtered(lambda line: line.move_id._his_vendor_moves())
            if set(vals) == {"purchase_line_id"} and not vendor.filtered(lambda line: line.parent_state == "posted"):
                # L'acheteur rattache une facture d'acompte en brouillon a sa commande : la Finance la controle
                # ensuite. En sudo, une fois le droit verifie : le coeur resynchronise toute la facture.
                self.check_access("write")
                return super(AccountMoveLine, self.sudo()).write(vals)
            vendor.move_id._his_check_bill_actor()
            vendor.filtered(
                lambda line: any(Move._field_will_change(line, vals, name) for name in AMOUNT_FIELDS & set(vals))
            )._his_check_bill_lines()
        res = super().write(vals)
        if "move_id" in vals:
            self._his_check_bill_lines()
        return res

    def unlink(self):
        self._his_check_bill_lines()
        return super().unlink()


class AccountPartialReconcile(models.Model):
    _inherit = "account.partial.reconcile"

    def _his_vendor_lines(self):
        return (self.debit_move_id | self.credit_move_id).filtered(
            lambda line: line.account_id.account_type == "liability_payable" and line.move_id._his_vendor_moves()
        )

    @api.model_create_multi
    def create(self, vals_list):
        partials = super().create(vals_list)
        if self.env.context.get("his_settling") is not SETTLING:
            for partial in partials:
                (partial.debit_move_id | partial.credit_move_id)._his_check_matching()
        return partials

    def write(self, vals):
        if PARTIAL_TERMS & set(vals) and not self.env.su and self._his_vendor_lines():
            raise UserError(_("A settled vendor bill is unreconciled, then reconciled again."))
        return super().write(vals)

    def unlink(self):
        # Delettree, la facture redevient a payer.
        if not self.env.su:
            self._his_vendor_lines().move_id._his_check_bill_actor()
        return super().unlink()


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def _his_recheck_bills(self):
        self.env["account.move"].search(
            [("invoice_line_ids.purchase_line_id.order_id", "in", self.ids), ("his_check_state", "=", "reserve")]
        )._his_run_check()
