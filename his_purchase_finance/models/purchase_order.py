# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""La commande : l'acheteur la prepare et l'envoie, seule la Finance la confirme.

- Envoyer a la Finance demande toujours le motif du choix (meme une seule
  offre) et applique la regle des devis : a partir de 100 000 DA HT, 3 devis,
  sinon une derogation ecrite (decision 3 du 2026-11-22).
- Une commande envoyee ne change plus que par la Finance, qui la confirme ou
  la renvoie a l'acheteur avec un motif.
- Confirmer exige un fournisseur valide, sans piece expiree ni non conforme
  (decision 4). L'approbation routee de his_purchase suit, inchangee.
"""

from markupsafe import Markup
from odoo import _, api, fields, models
from odoo.addons.his_purchase.models.his_purchase_followup import add_working_days
from odoo.addons.his_purchase.models.purchase_order import BY_BUTTON
from odoo.exceptions import UserError
from odoo.tools import format_amount
from odoo.tools.misc import format_date
from odoo.tools.safe_eval import safe_eval, time

from .common import is_finance, is_finance_staff

QUOTE_THRESHOLD = 100_000
QUOTES_REQUIRED = 3
DAYS_TO_CONFIRM = 2
LOCKED_WHEN_SENT = {"partner_id", "currency_id", "order_line"}
# Ecrits seulement par le code (en sudo) : « readonly » ne protege pas d'un appel RPC.
SUDO_ONLY_FIELDS = {
    "his_sent_to_finance_on",
    "his_sent_to_finance_by_id",
    "his_service_done_by_id",
    "his_service_done_on",
    "his_service_period",
    "his_service_note",
    "his_closed_on",
    "his_closed_by_id",
}
CHOICE_FIELDS = {"his_choice_criterion", "his_choice_note", "his_chosen_by_id", "his_chosen_on"}
# Commande confirmee : seule la Finance la change (delegation absente, decision 5
# du courrier a la Finance du 2026-11-24). Les lignes d'acompte restent libres :
# la facture d'acompte est mise en reserve, sa liberation vaut autorisation.
LOCKED_WHEN_CONFIRMED = {"partner_id", "currency_id", "payment_term_id"}
LOCKED_LINE_FIELDS = {"product_id", "product_qty", "product_uom_id", "price_unit", "discount", "tax_ids", "order_id"}


def shown_changes(records, names, before=None):
    """Sans `before` : les valeurs lisibles. Avec : « champ : avant -> apres » de ce qui a change."""

    def shown(value):
        return ", ".join(value.mapped("display_name")) if isinstance(value, models.BaseModel) else f"{value:.15g}"

    values = {(record, name): shown(record[name]) or "-" for record in records for name in names}
    if before is None:
        return values
    return ", ".join(
        f"{record.display_name} / {record._fields[name]._description_string(record.env)}: {before[record, name]} -> {value}"
        for (record, name), value in values.items()
        if before[record, name] != value
    )


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    his_sent_to_finance_on = fields.Datetime(string="Sent to Finance On", readonly=True, copy=False, tracking=True)
    his_sent_to_finance_by_id = fields.Many2one("res.users", string="Sent to Finance By", readonly=True, copy=False)
    his_finance_confirms = fields.Boolean(related="company_id.his_finance_confirms")
    his_can_confirm = fields.Boolean(compute="_compute_his_can_confirm")
    his_locked_for_me = fields.Boolean(compute="_compute_his_locked_for_me")
    his_can_send = fields.Boolean(string="Can Send to Finance", compute="_compute_his_can_send")

    @api.depends_context("uid")
    def _compute_his_can_send(self):
        self.his_can_send = self.env["his.purchase.request"]._his_is_purchasing()

    @api.depends("company_id.his_finance_confirms", "his_sent_to_finance_on")
    @api.depends_context("uid")
    def _compute_his_can_confirm(self):
        finance = is_finance(self.env)
        for order in self:
            order.his_can_confirm = not order.his_finance_confirms or (
                finance and bool(order.his_sent_to_finance_on) and not order._his_needs_finance_head()
            )

    def _his_reaches(self, threshold, amount=None):
        """Le montant HT (devise de la societe) atteint `threshold` ; un seuil a 0 coupe le controle."""
        self.ensure_one()
        amount = self._his_amount_company() if amount is None else amount
        return bool(threshold) and self.company_id.currency_id.compare_amounts(amount, threshold) >= 0

    def _his_is_large(self, amount=None):
        return self._his_reaches(self.company_id.his_finance_head_order_threshold, amount)

    def _his_needs_finance_head(self):
        """Grosse commande que seul le Responsable Finance confirme (et pas l'utilisateur courant)."""
        self.ensure_one()
        return (
            not self.env.su
            and self._his_is_large()
            and not self.env.user.has_group("his_purchase_finance.group_finance_head")
        )

    def _his_finance_heads(self):
        group = self.env.ref("his_purchase_finance.group_finance_head")
        return group.sudo().all_user_ids.filtered(lambda u: u.active and not u.share)

    def _his_check_thresholds_kept(self, before):
        """Une commande confirmee ne franchit pas un seuil sans son approbateur (before : montants avant)."""
        if self.env.su:
            return
        for order in self.filtered(
            lambda o: o.company_id.his_finance_confirms and o.state in ("to approve", "purchase")
        ):
            old = before.get(order.id, 0)
            if order._his_needs_finance_head() and not order._his_is_large(old):
                raise UserError(
                    _("%s would reach the Finance Head threshold: only the Finance Head changes it.", order.name)
                )
            director = order.company_id.his_director_quote_threshold
            if (
                order.state == "purchase"
                and order._his_reaches(director)
                and not order._his_reaches(director, old)
                and not self.env.user.has_group("his_purchase.group_purchase_director")
            ):
                raise UserError(
                    _("%s would reach the quote threshold: the executive director must approve it.", order.name)
                )

    @api.depends("company_id.his_finance_confirms", "his_sent_to_finance_on", "state")
    @api.depends_context("uid")
    def _compute_his_locked_for_me(self):
        """Le formulaire montre en lecture seule ce que write() refuserait."""
        locked = self.browse() if is_finance(self.env) else self._his_locked_orders()
        for order in self:
            order.his_locked_for_me = order in locked

    # ------------------------------------------------------------------
    # Regle des devis
    # ------------------------------------------------------------------

    def _his_amount_company(self):
        """Montant HT dans la devise de la societe : le seuil est en dinars."""
        self.ensure_one()
        return self.currency_id._convert(
            self.amount_untaxed, self.company_id.currency_id, self.company_id, self.date_order or fields.Date.today()
        )

    def _his_quote_count(self):
        self.ensure_one()
        return 1 + len(self._his_competitors())

    def _his_needs_quote_exception(self):
        self.ensure_one()
        currency = self.company_id.currency_id
        return (
            currency.compare_amounts(self._his_amount_company(), QUOTE_THRESHOLD) >= 0
            and self._his_quote_count() < QUOTES_REQUIRED
        )

    # ------------------------------------------------------------------
    # Envoi a la Finance, retour a l'acheteur
    # ------------------------------------------------------------------

    def _his_check_sendable(self):
        if not self.env.su and is_finance_staff(self.env.user):
            raise UserError(_("Finance does not prepare purchase orders: a buyer sends them."))
        for order in self:
            if order.state not in ("draft", "sent"):
                raise UserError(_("%s is not a request for quotation any more.", order.name))
            if order.his_sent_to_finance_on:
                raise UserError(_("%s is already with Finance.", order.name))

    def _his_generated_names(self):
        """Noms des PDF qu'Odoo produit lui-meme pour la commande : pas des devis."""
        self.ensure_one()
        names = set()
        for report in self.env["ir.actions.report"].sudo().search([("model", "=", "purchase.order")]):
            if report.print_report_name:
                names.add(safe_eval(report.print_report_name, {"object": self, "time": time}))
        return names

    def _his_quote_files(self):
        self.ensure_one()
        generated = self._his_generated_names()
        attachments = (
            self.env["ir.attachment"].sudo().search([("res_model", "=", "purchase.order"), ("res_id", "=", self.id)])
        )
        return attachments.filtered(lambda a: a.name.rsplit(".", 1)[0] not in generated)

    def _his_check_quote_file(self):
        """Procedure 3.1 : un devis ou une offre documentee, jointe a la commande."""
        for order in self:
            if not order._his_quote_files():
                raise UserError(_("Attach the supplier's quote to %s before sending it to Finance.", order.name))

    def _his_post_comparison(self):
        """Procedure 3.2 : le tableau comparatif des offres, joint au dossier."""
        self.ensure_one()
        offers = self | self._his_competitors()
        headers = [_("Supplier"), _("Excl. Tax"), _("Incl. Tax"), _("Delivery"), _("Payment Terms"), _("Quote File")]
        head = Markup("").join(Markup("<th>%s</th>") % h for h in headers)
        rows = Markup("")
        for offer in offers:
            cells = [
                offer.partner_id.name + (" ✔" if offer == self else ""),
                offer.currency_id.format(offer.amount_untaxed),
                offer.currency_id.format(offer.amount_total),
                fields.Date.to_string(offer.date_planned) if offer.date_planned else "",
                offer.payment_term_id.name or "",
                _("Yes") if offer._his_quote_files() else _("No"),
            ]
            rows += Markup("<tr>%s</tr>") % Markup("").join(Markup("<td>%s</td>") % c for c in cells)
        self.message_post(
            body=Markup("<p>%s</p><table class='table table-sm'><tr>%s</tr>%s</table>")
            % (_("Comparison of the offers (✔ chosen):"), head, rows)
        )

    def action_his_send_to_finance(self):
        self.ensure_one()
        self._his_check_sendable()
        self._his_confirm_checks()
        if self._his_contract_covers():
            # Le contrat-cadre a ete mis en concurrence : il tient lieu de choix.
            self.with_context(his_choice_write=True).write(
                {
                    "his_choice_criterion": "usual_supplier",
                    "his_choice_note": _("Framework contract %s", self.requisition_id.name),
                    "his_chosen_by_id": self.env.user.id,
                    "his_chosen_on": fields.Datetime.now(),
                }
            )
            return self._his_mark_sent()
        self._his_check_quote_file()
        action = self._his_action_choice()
        action["name"] = _("Send to Finance")
        action["context"]["his_send_to_finance"] = True
        if not self._his_competitors():
            # Une seule offre : « Meilleur prix » ne veut rien dire, l'acheteur choisit.
            action["context"]["default_criterion"] = False
        return action

    def _his_contract_covers(self):
        """Le contrat-cadre lie couvre vraiment la commande : en cours, meme
        fournisseur, et chaque article de la commande y figure."""
        self.ensure_one()
        contract = self.requisition_id
        if not contract or contract.state not in ("confirmed", "done"):
            return False
        if contract.vendor_id.commercial_partner_id != self.partner_id.commercial_partner_id:
            return False
        products = self.order_line.filtered(lambda line: not line.display_type).product_id
        return bool(products) and not (products - contract.line_ids.product_id)

    def _his_mark_sent(self):
        self._his_check_sendable()
        Step = self.env["his.purchase.step"]
        for order in self:
            Step._his_check("order_created", order)
        for order in self:
            vals = {"his_sent_to_finance_on": fields.Datetime.now(), "his_sent_to_finance_by_id": self.env.user.id}
            if order.his_supplier_answer == "pending":
                # Plus de relance au fournisseur : son offre est retenue.
                vals["his_supplier_answer"] = "quoted"
            order.sudo().write(vals)
            order.message_post(body=_("Sent to Finance for confirmation by %s.", self.env.user.name))
            if order._his_competitors():
                order._his_post_comparison()
            Step._his_log("order_created", order)
        self._his_sync_step()
        return True

    def action_open_his_return(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Return to Buyer"),
            "res_model": "his.finance.return",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    def _his_return(self, reason):
        if not is_finance(self.env):
            raise UserError(_("Only Finance can return an order to the buyer."))
        for order in self:
            if not order.his_sent_to_finance_on or order.state not in ("draft", "sent"):
                raise UserError(_("%s is not waiting for Finance.", order.name))
            buyer = order.his_sent_to_finance_by_id or order.user_id
            order.sudo().with_context(his_choice_write=True).write(
                {
                    "his_sent_to_finance_on": False,
                    "his_sent_to_finance_by_id": False,
                    "his_choice_criterion": False,
                    "his_choice_note": False,
                    "his_chosen_by_id": False,
                    "his_chosen_on": False,
                }
            )
            order._his_notify(buyer, lambda r, name=self.env.user.name: r._his_text_returned(name, reason))
        self._his_sync_step()

    def _his_text_returned(self, user_name, reason):
        return _("Returned to the buyer by %(user)s: %(reason)s", user=user_name, reason=reason)

    def _his_text_paid(self, payment, bills):
        return _(
            "Supplier %(supplier)s paid: %(amount)s on %(date)s for %(bills)s. Finance holds the payment proof.",
            supplier=payment.partner_id.name,
            amount=format_amount(self.env, payment.amount, payment.currency_id),
            date=format_date(self.env, payment.date),
            bills=", ".join(bills.mapped("name")),
        )

    # ------------------------------------------------------------------
    # ORM : une commande envoyee ne change plus que par la Finance
    # ------------------------------------------------------------------

    def _his_locked_orders(self):
        """Envoyees a la Finance, ou confirmees par elle et en attente d'approbation."""
        return self.filtered(
            lambda o: (
                o.company_id.his_finance_confirms
                and ((o.his_sent_to_finance_on and o.state in ("draft", "sent")) or o.state == "to approve")
            )
        )

    def _his_check_not_with_finance(self):
        if is_finance(self.env):
            return
        locked = self._his_locked_orders()
        if locked:
            raise UserError(_("%s is with Finance: ask Finance to return it before changing it.", locked[0].name))

    def _his_check_confirmed_unchanged(self):
        """Une commande confirmee ne change plus que par la Finance."""
        if is_finance(self.env):
            return
        confirmed = self.filtered(lambda o: o.company_id.his_finance_confirms and o.state == "purchase")
        if confirmed:
            raise UserError(_("%s is confirmed: only Finance can change it.", confirmed[0].name))

    def _his_log_edit(self, changes):
        """Changer une commande confirmee la valide a nouveau : l'etape est notee et garde ses paires."""
        Step = self.env["his.purchase.step"]
        for order in self.filtered(lambda o: o.state in ("to approve", "purchase") and Step._his_active(o)):
            Step._his_check("order_validated", order)
            Step._his_log("order_validated", order, reason=_("Changed after confirmation: %s", changes))

    def button_cancel(self):
        # Ni une commande confirmee, ni une commande qui attend la Finance :
        # sinon l'acheteur la retire de la file de la Finance sans trace de decision.
        self._his_check_confirmed_unchanged()
        self._his_check_not_with_finance()
        return super().button_cancel()

    def _his_check_no_bypass(self):
        """Un devis ne passe en commande que par la confirmation de la Finance (button_confirm)."""
        if self.env.su or (is_finance(self.env) and self.env.context.get("his_confirming") is BY_BUTTON):
            return
        rfqs = self.filtered(lambda o: o.company_id.his_finance_confirms and o.state in ("draft", "sent"))
        if rfqs:
            raise UserError(_("Only Finance confirms purchase orders: use “Send to Finance”."))

    def write(self, vals):
        if SUDO_ONLY_FIELDS & set(vals) and not self.env.su:
            raise UserError(_("These fields are set by the Finance workflow only."))
        if LOCKED_WHEN_SENT & set(vals):
            self._his_check_not_with_finance()
        if LOCKED_WHEN_CONFIRMED & set(vals):
            self._his_check_confirmed_unchanged()
        if CHOICE_FIELDS & set(vals) and not self.env.su:
            # La cle his_choice_write de his_purchase se met dans un contexte RPC :
            # le choix ne s'ecrit que sur un devis encore chez l'acheteur.
            frozen = self.filtered(
                lambda o: (
                    o.company_id.his_finance_confirms
                    and (o.his_sent_to_finance_on or o.state not in ("draft", "sent"))
                    and not (is_finance(self.env) and o.state in ("draft", "sent"))
                )
            )
            if frozen:
                raise UserError(_("The supplier choice of %s is recorded and cannot be changed.", frozen[0].name))
        names = LOCKED_WHEN_CONFIRMED & set(vals)
        confirmed = self.filtered(lambda o: o.state in ("to approve", "purchase")) if names else self.browse()
        before = shown_changes(confirmed, names)
        res = super().write(vals)
        for order in confirmed:
            if changes := shown_changes(order, names, before):
                order._his_log_edit(changes)
        return res

    def _his_director_reason(self):
        reason = super()._his_director_reason()
        if reason or not self.company_id.his_finance_confirms:
            return reason
        threshold = self.company_id.his_director_quote_threshold
        if threshold and self.company_id.currency_id.compare_amounts(self._his_amount_company(), threshold) >= 0:
            return _(
                "%(order)s is %(threshold)s or more excl. tax: the executive director approves the chosen quote.",
                order=self.name,
                threshold=format_amount(self.env, threshold, self.company_id.currency_id),
            )
        return None

    def _approval_allowed(self):
        # Jamais confirmer et approuver d'un clic quand le Directeur doit approuver : la commande passe
        # « a approuver » et l'approbation reste une etape a part (cas du Directeur interimaire de la Finance).
        if (
            self.env.context.get("his_confirming") is BY_BUTTON
            and self.company_id.his_finance_confirms
            and self._his_director_reason()
        ):
            return False
        return super()._approval_allowed()

    def button_approve(self, force=False):
        self._his_check_no_bypass()
        Step = self.env["his.purchase.step"]
        # L'approbation du directeur, quand une raison l'exige : c'est l'approbation du devis retenu.
        by_director = self.filtered(lambda o: o.state == "to approve" and o._his_director_reason())
        if not self.env.user.has_group("his_purchase.group_purchase_director"):
            by_director = self.browse()
        for order in by_director:
            Step._his_check("quote_approved", order)
        res = super().button_approve(force=force)
        for order in by_director.filtered(lambda o: o.state == "purchase"):
            Step._his_log("quote_approved", order, decision="approved")
        return res

    # ------------------------------------------------------------------
    # Confirmation par la Finance
    # ------------------------------------------------------------------

    def button_confirm(self):
        to_check = self.filtered(lambda o: o.state in ("draft", "sent") and o.company_id.his_finance_confirms)
        if to_check and not is_finance(self.env):
            raise UserError(_("Only Finance confirms purchase orders: use “Send to Finance”."))
        for order in to_check:
            if not order.his_sent_to_finance_on:
                raise UserError(_("%s has not been sent to Finance yet.", order.name))
            if order._his_needs_finance_head():
                raise UserError(
                    _(
                        "%(order)s is %(threshold)s or more excl. tax: only the Finance Head confirms it. "
                        "Can act: %(users)s.",
                        order=order.name,
                        threshold=format_amount(
                            self.env, order.company_id.his_finance_head_order_threshold, order.company_id.currency_id
                        ),
                        users=", ".join(order._his_finance_heads().mapped("name")) or _("nobody holds this right"),
                    )
                )
            # separation des taches : celui qui monte la commande ne la confirme pas
            self.env["his.purchase.step"]._his_check("order_validated", order)
            blockers = order.partner_id._his_supplier_blockers()
            if blockers:
                raise UserError(
                    _("%(order)s cannot be confirmed: %(reasons)s.", order=order.name, reasons="; ".join(blockers))
                )
        res = super().button_confirm()
        for order in to_check.filtered(lambda o: o.state in ("to approve", "purchase")):
            self.env["his.purchase.step"]._his_log("order_validated", order)
        return res

    def _his_check_request_quantities(self):
        # Le complement autorise par le responsable achats a l'envoi vaut pour
        # la confirmation de la Finance (qui n'est pas responsable achats).
        sender = self.his_sent_to_finance_by_id
        if (
            is_finance(self.env)
            and sender
            and not self.env.user.has_group("purchase.group_purchase_manager")
            and sender.has_group("purchase.group_purchase_manager")
        ):
            return super(PurchaseOrder, self.with_user(sender))._his_check_request_quantities()
        return super()._his_check_request_quantities()

    # ------------------------------------------------------------------
    # Suivi : l'a-faire de la Finance
    # ------------------------------------------------------------------

    @api.model
    def _his_finance_users(self):
        users = self.env.ref("his_purchase_finance.group_finance").all_user_ids.filtered(
            lambda u: u.active and not u.share
        )
        # Les comptes d'administration ont tout : l'a-faire va aux vrais comptables.
        staff = users.filtered(lambda u: not u.has_group("base.group_system"))
        return staff or users

    def _his_step(self):
        self.ensure_one()
        if self.state in ("draft", "sent") and self.his_sent_to_finance_on:
            since = self.his_step_since or fields.Date.context_today(self)
            return {
                "key": "finance_confirm",
                "label": _("Confirm purchase order %s", self.name),
                "owner": self._his_finance_heads() if self._his_is_large() else self._his_finance_users(),
                "due": add_working_days(since, DAYS_TO_CONFIRM),
                "chain": [],
            }
        return super()._his_step()


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    def _his_locked_lines(self):
        """Toutes, sauf un vrai acompte du coeur : sans article ni quantite. Le drapeau seul ne suffit pas."""
        return self.filtered(lambda line: not line.is_downpayment or line.product_id or line.product_qty)

    @staticmethod
    def _his_amounts(orders):
        return {order.id: order._his_amount_company() for order in orders}

    @api.model_create_multi
    def create(self, vals_list):
        orders = self.env["purchase.order"].browse({vals["order_id"] for vals in vals_list if vals.get("order_id")})
        before = self._his_amounts(orders)
        lines = super().create(vals_list)
        lines.order_id._his_check_not_with_finance()
        lines._his_locked_lines().order_id._his_check_confirmed_unchanged()
        lines.order_id._his_check_thresholds_kept(before)
        for line in lines._his_locked_lines().filtered(lambda line: not line.display_type):
            line.order_id._his_log_edit(_("%(line)s added", line=line.display_name))
        return lines

    def write(self, vals):
        # La commande de depart, et celle ou la ligne arrive.
        target = self.env["purchase.order"].browse(vals.get("order_id"))
        (self.order_id | target)._his_check_not_with_finance()
        if LOCKED_LINE_FIELDS & set(vals):
            self._his_locked_lines().order_id._his_check_confirmed_unchanged()
        before = self._his_amounts(self.order_id | target)
        names = LOCKED_LINE_FIELDS & set(vals)
        bought = self._his_locked_lines().filtered(lambda line: not line.display_type) if names else self.browse()
        orders = {line: line.order_id for line in bought}
        shown = shown_changes(bought, names)
        res = super().write(vals)
        if LOCKED_LINE_FIELDS & set(vals):
            # Une ligne d'acompte ne devient pas un achat.
            self._his_locked_lines().order_id._his_check_confirmed_unchanged()
            self.order_id._his_check_thresholds_kept(before)
        for line in bought:
            if changes := shown_changes(line, names, shown):
                (orders[line] | line.order_id)._his_log_edit(changes)
        return res

    def unlink(self):
        self.order_id._his_check_not_with_finance()
        self._his_locked_lines().order_id._his_check_confirmed_unchanged()
        for line in self._his_locked_lines().filtered(lambda line: not line.display_type):
            line.order_id._his_log_edit(_("%(line)s removed", line=line.display_name))
        return super().unlink()
