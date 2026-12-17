# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Une vente payee ne change plus, et un remboursement porte sur un ticket et un responsable (§4.3).

Le coeur donne au comptoir tous les droits sur les ventes, les lignes et les
paiements : une vente retouchee apres coup baisserait les especes attendues
sans fiche d'ecart. Le serveur controle l'autorisation enregistree par la
caisse, pas le code PIN lui-meme (verifie dans le navigateur, comme la
connexion pos_hr).
"""

from odoo import _, api, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare

PAID = ("paid", "done", "invoiced")
# Pose dans le contexte par le paiement : un objet, qu'un appel RPC ne peut pas fournir.
PAY_STEP = object()
ORDER_FROZEN = {
    "session_id",
    "config_id",
    "lines",
    "payment_ids",
    "amount_total",
    "amount_paid",
    "amount_tax",
    "amount_return",
    "fiscal_position_id",
    "company_id",
    "user_id",
    "employee_id",
}
LINE_FROZEN = {
    "order_id",
    "product_id",
    "qty",
    "price_unit",
    "price_subtotal",
    "price_subtotal_incl",
    "discount",
    "tax_ids",
    "refunded_orderline_id",
    "his_authorized_by_id",
    "his_authorization_kind",
    "his_authorization_reason",
}
PAYMENT_FROZEN = {"pos_order_id", "session_id", "amount", "payment_method_id", "payment_date", "is_change"}


def _check_open(orders):
    """Refuse de toucher a une vente payee ; les traitements du systeme passent en sudo."""
    if not orders.env.su and any(order.state in PAID for order in orders.sudo()):
        raise AccessError(_("A paid order does not change: refund it with a POS manager."))


class PosOrder(models.Model):
    _inherit = "pos.order"

    def _his_gives_back(self):
        return self.amount_total < 0 or sum(self.payment_ids.mapped("amount")) < 0

    def _his_raise_refund(self):
        raise UserError(_("A refund needs its original ticket and the authorisation of a POS manager."))

    def _his_refund_lines(self):
        """Ce qui rend de l'argent : une quantite negative, ou un prix negatif sur une vente qui en rend."""
        self.ensure_one()
        gives_back = self._his_gives_back()
        return self.lines.filtered(lambda line: line.qty < 0 or (gives_back and line.qty * line.price_unit < 0))

    def _his_check_refunds(self):
        user = self.env.user
        is_manager = user.has_group("point_of_sale.group_pos_manager")
        for order in self.filtered(lambda o: o.session_id.config_id.restrict_price_control):
            config = order.session_id.config_id.sudo()
            for line in order._his_refund_lines():
                if is_manager and not line.his_authorization_kind:
                    # Au back-office, le responsable connecte s'autorise lui-meme : on l'inscrit.
                    line.write(
                        {
                            "his_authorization_kind": "refund",
                            "his_authorized_by_id": user.sudo().employee_id.id,
                            "his_authorization_reason": _("Back-office refund by %s", user.name),
                        }
                    )
                approved = line.his_authorization_kind == "refund" and (
                    is_manager or (config.module_pos_hr and line.his_authorized_by_id in config.advanced_employee_ids)
                )
                if not line.refunded_orderline_id or not approved:
                    order._his_raise_refund()
                line._his_check_within_ticket()
            if not order._his_refund_lines() and order._his_gives_back():
                order._his_raise_refund()  # de l'argent rendu sans aucune ligne de retour

    def _his_check_discounts(self):
        """Une remise porte l'autorisation d'un responsable, comme un remboursement (§4.3).

        Les prix poses par le code (repas sur credits, tarif degressif Copy Center) passent par le
        prix unitaire, jamais par la remise. Un prix change a la main reste controle par la caisse.
        """
        is_manager = self.env.user.has_group("point_of_sale.group_pos_manager")
        for order in self.filtered(lambda o: o.session_id.config_id.restrict_price_control):
            config = order.session_id.config_id.sudo()
            for line in order.lines.filtered(lambda line: line.discount and line.qty > 0):
                if is_manager and not line.his_authorization_kind:
                    # Au back-office, le responsable connecte s'autorise lui-meme : on l'inscrit.
                    line.write(
                        {
                            "his_authorization_kind": "discount",
                            "his_authorized_by_id": self.env.user.sudo().employee_id.id,
                            "his_authorization_reason": _("Back-office discount by %s", self.env.user.name),
                        }
                    )
                # Une ligne de formule suit l'autorisation de sa formule.
                signed = line if line.his_authorization_kind else line.combo_parent_id
                approved = signed.his_authorization_kind in ("discount", "price") and (
                    is_manager or (config.module_pos_hr and signed.his_authorized_by_id in config.advanced_employee_ids)
                )
                if not approved:
                    raise UserError(
                        _("%s: a discount needs the authorisation of a POS manager.", line.full_product_name)
                    )

    def action_pos_order_paid(self):
        if not self.env.su:
            for order in self:
                if order.session_id.state == "closed":
                    raise UserError(_("The session of %s is closed.", order.name))
                # La reventilation par caisse : la position de la caisse, pas celle du navigateur.
                config = order.session_id.config_id
                if config.tax_regime_selection and config.default_fiscal_position_id:
                    order.fiscal_position_id = config.default_fiscal_position_id
            # Le total et le paye se relisent des lignes et des paiements, jamais de ce que l'appelant annonce.
            self._compute_prices()
            self._his_check_refunds()
            self._his_check_discounts()
        return super(PosOrder, self.with_context(his_pay_step=PAY_STEP)).action_pos_order_paid()

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            # La caisse envoie ses ventes deja payees ; le coeur les paie ensuite (_process_saved_order) :
            # elles naissent en brouillon, et passent toutes par action_pos_order_paid.
            vals_list = [
                {**vals, "state": "cancel" if vals.get("state") == "cancel" else "draft"} for vals in vals_list
            ]
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and self.env.context.get("his_pay_step") is not PAY_STEP:
            if ORDER_FROZEN & vals.keys():
                _check_open(self)
            if vals.get("state") in PAID and any(order.state not in PAID for order in self):
                raise AccessError(_("A paid order is paid at the till or with the Payment button."))
        return super().write(vals)


class PosOrderLine(models.Model):
    _inherit = "pos.order.line"

    def _his_check_within_ticket(self):
        """Le meme article, pas plus que vendu (remboursements precedents compris), pas plus cher."""
        self.ensure_one()
        origin = self.refunded_orderline_id.sudo()
        back = origin.refund_orderline_ids.filtered(
            lambda line: line.order_id.state in PAID or line.order_id == self.order_id
        )
        digits = origin.currency_id.rounding
        price, sold = (line.price_unit * (1 - (line.discount or 0) / 100) for line in (self, origin))
        if (
            origin.order_id.state not in PAID
            or self.product_id != origin.product_id
            or float_compare(-sum(back.mapped("qty")), origin.qty, precision_digits=3) > 0
            or float_compare(price, sold, precision_rounding=digits) > 0
        ):
            raise UserError(_("%s: a refund gives back no more than its ticket.", self.full_product_name))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        _check_open(lines.order_id)
        return lines

    def write(self, vals):
        if LINE_FROZEN & vals.keys():
            _check_open(self.order_id | self.env["pos.order"].browse(vals.get("order_id")))
        return super().write(vals)

    def unlink(self):
        _check_open(self.order_id)
        return super().unlink()


class PosPayment(models.Model):
    _inherit = "pos.payment"

    @api.model_create_multi
    def create(self, vals_list):
        payments = super().create(vals_list)
        _check_open(payments.pos_order_id)
        return payments

    def write(self, vals):
        if PAYMENT_FROZEN & vals.keys():
            _check_open(self.pos_order_id | self.env["pos.order"].browse(vals.get("pos_order_id")))
        return super().write(vals)

    def unlink(self):
        _check_open(self.pos_order_id)
        return super().unlink()
