from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_is_zero


def format_credits(env, amount):
    """2.5 -> "2,5" for a French reader, 1.0 -> "1" (recette P-25)."""
    point = env["res.lang"]._get_data(code=env.lang or "en_US").decimal_point or "."
    return f"{amount:g}".replace(".", point)


class PosOrder(models.Model):
    """Where credits actually move.

    Both directions run here, on the server, when a validated order is saved:
    selling a plan grants credits, ringing up the student meal spends them. The
    browser only ever asks for these things politely — it cannot perform them,
    so a cashier with the developer console open still cannot invent a credit.
    """

    _inherit = "pos.order"

    his_ticket_sent = fields.Boolean(string="Ticket Emailed", copy=False, readonly=True)

    def _process_saved_order(self, draft):
        # A ticked "Invoice" box on a meal eaten on credits gets the ticket
        # instead (see _generate_pos_order_invoice); refusing would roll back
        # the whole sync and the meal already served.
        if self.to_invoice and self._his_on_credits_only():
            self.to_invoice = False
        res = super()._process_saved_order(draft)
        if not draft and self.state != "cancel":
            self._apply_meal_credits()
            self._his_send_ticket()
        return res

    def _his_send_ticket(self):
        """Email the ticket from the server, once, when the paid order is saved.

        A sale gets a ticket, not an invoice (loi 04-02, art. 10): skipped when
        the order is invoiced (core emails the invoice), and for a customer
        without an email. Queued, never sent inside the till's request
        (his_mail_async); the queue's cron is woken after the commit.
        """
        self.ensure_one()
        if self.his_ticket_sent or self.to_invoice or not self.partner_id.email:
            return
        template = self.env.ref("his_meal_management.mail_template_pos_ticket", raise_if_not_found=False)
        if not template:
            return
        # sudo: a cashier may not read the student's balance printed on it.
        template.sudo().send_mail(self.id, force_send=False)
        self.his_ticket_sent = True
        self.env.ref("mail.ir_cron_mail_scheduler_action")._trigger()

    def _his_on_credits_only(self):
        """Nothing to pay: every meal on it was eaten on credits."""
        self.ensure_one()
        return self.currency_id.is_zero(self.amount_total) and any(line._his_is_credit_meal() for line in self.lines)

    def _generate_pos_order_invoice(self):
        """No invoice for a meal eaten on credits (decision of 2026-10-17).

        The plan is an advance payment: invoiced and taxed when it is sold.
        Serving the meal is not a sale, and a 0 DA invoice was a numbered
        invoice with nothing behind it. Every way in - the till, the back
        office's button, the receipt's QR - ends here.
        """
        if any(order._his_on_credits_only() for order in self):
            raise UserError(
                _(
                    "A meal eaten on credits is not invoiced: the meal plan was invoiced "
                    "when it was sold. The ticket is the student's receipt."
                )
            )
        return super()._generate_pos_order_invoice()

    def _his_ticket_lines(self):
        """The lines a customer reads: a formula's dish and drink are part of it."""
        return self.lines.filtered(lambda line: not line.combo_parent_id)

    def _his_ticket_credits_left(self):
        """Balance after this order, for a customer holding a plan; else False."""
        partner = self.partner_id.sudo()
        if not (partner.meal_active_plan or partner.meal_credits_remaining):
            return False
        return format_credits(self.env, partner.meal_credits_remaining)

    def _already_applied(self):
        """Orders can be re-synced. Credits must move exactly once."""
        self.ensure_one()
        return bool(self.env["his.meal.transaction"].sudo().search_count([("pos_order_id", "=", self.id)], limit=1))

    def _apply_meal_credits(self):
        self.ensure_one()
        if self._already_applied():
            return

        plan_lines = self.lines.filtered(lambda line: line.product_id.meal_credits > 0)
        meal_lines = self.lines.filtered(lambda line: line._his_is_credit_meal())

        if not plan_lines and not meal_lines:
            return

        if not self.partner_id:
            raise UserError(
                _(
                    "Scan the student's card before validating: this order carries a "
                    "meal plan or a student meal but has no student on it."
                )
            )

        # sudo() so a cashier who is not allowed to touch subscriptions still
        # gets the credit moved. It bypasses access rights without changing the
        # user, so the ledger still records who was at the till.
        partner = self.partner_id.sudo()

        # Refunds (recette P-24, decision of 2026-10-17): the money going back
        # over the counter takes the plan's credits with it; a refunded meal
        # gives its credits back. Both run before anything is spent.
        refunds = (plan_lines | meal_lines).filtered(lambda line: line.qty < 0)
        refunds._his_refund_meal_credits(partner)
        plan_lines -= refunds
        meal_lines -= refunds

        for line in plan_lines:
            # Audit S-5: credits are only as good as the money taken for them.
            # A plan at 0, or at its price with the discount button pressed,
            # used to hand over every credit as an ordinary purchase.
            # Same definition of "paid" as the free-meal test below.
            paid = line._his_meal_price_paid()
            rounding = self.currency_id.rounding
            if line.qty > 0 and float_compare(paid, line.product_id.lst_price, precision_rounding=rounding) < 0:
                raise UserError(
                    _(
                        "%(plan)s must be sold at its price, %(price)s. Meal credits are "
                        "not granted on a discounted or zero-priced plan.",
                        plan=line.product_id.display_name,
                        price=self.currency_id.format(line.product_id.lst_price),
                    )
                )
            for _n in range(int(line.qty)):
                partner._grant_meal_credits(line.product_id, pos_order=self)

        # One call per meal served, not one per order line: the ledger has kept
        # a line per meal since it was written, and a cashier reading it back
        # wants to see two meals, not one line saying "2". What changes is that
        # each meal now costs what its own product says - 0.5 for a 300 DA
        # meal, 1 for a 600 DA one - instead of exactly one credit.
        #
        # The product is passed explicitly because the ledger used to read it
        # back off the till's config, which cannot tell two meals apart.
        #
        # A ticket short of credits raises partway through and the whole order
        # rolls back, so no meal is ever charged that the student did not get.
        #
        # This is the only caller that opts into the allowance. A student who
        # has bought a plan may take two meals on an empty card; the third is
        # refused here exactly as every meal was before. Nothing else in the
        # module passes allow_overdraft - least of all the correction wizard,
        # which uses the same method to take credits back.
        # Read before the first meal is taken, for the refusal below (recette
        # P-08: "no meal credits available" said to a student holding 2.5).
        left = partner.meal_credits_remaining
        try:
            for line in meal_lines:
                cost = line.product_id.meal_credit_cost
                for _i in range(int(line.qty)):
                    partner._consume_meal_credit(
                        amount=cost,
                        pos_order=self,
                        product=line.product_id,
                        allow_overdraft=True,
                    )
        except UserError:
            raise UserError(
                _(
                    "%(person)s has %(left)s meal credit(s) left; this order needs %(needed)s.",
                    person=partner.display_name,
                    left=format_credits(self.env, left),
                    needed=format_credits(
                        self.env, sum(line.product_id.meal_credit_cost * line.qty for line in meal_lines)
                    ),
                )
            ) from None

    @api.model
    def _get_invoice_lines_values(self, line_values, pos_line, move_type):
        """Say on the invoice what a meal at 0 DA was really paid with.

        Only on an order with something else to pay: a meal eaten on credits
        alone is never invoiced. On the invoice it stays at zero: the money
        came in when the pack was sold, and invoicing the meal at its price
        would book the same revenue twice. But a line reading "Repas 600 -
        0,00" tells the student nothing, so the credits it took and what they
        are worth go into the line's label. The amounts are left alone.
        """
        values = super()._get_invoice_lines_values(line_values, pos_line, move_type)
        if values.get("display_type") or not pos_line._his_is_credit_meal():
            return values
        order = pos_line.order_id
        spent = format_credits(self.env, pos_line.product_id.meal_credit_cost * pos_line.qty)
        price = pos_line.product_id.lst_price
        # A formula is priced 0 (eaten on credits only): "value 0,00 DA" would
        # say it is worth nothing.
        if order.currency_id.is_zero(price):
            note = _("Paid with %(credits)s meal credit(s)", credits=spent)
        else:
            note = _(
                "Paid with %(credits)s meal credit(s), value %(value)s",
                credits=spent,
                value=order.currency_id.format(price * pos_line.qty),
            )
        values["name"] = f"{values['name']}\n{note}" if values.get("name") else note
        return values


class PosOrderLine(models.Model):
    """One line, and the only question this module asks of it."""

    _inherit = "pos.order.line"

    def _his_refund_meal_credits(self, partner):
        """Undo what the refunded lines did to `partner`'s credits.

        A plan: its credits leave the wallet, refused if they are no longer
        there - already eaten, the refund is the officer's call. A meal: its
        credits come back, but only for a refund of a meal this student really
        ate on credits; a negative line typed at the till mints nothing.
        """
        for line in self:
            qty = -line.qty
            product = line.product_id
            if product.meal_credits > 0:
                # L'argent d'un forfait ne se rend que sur son propre ticket.
                if not line._his_refunds_credits_of(partner):
                    raise UserError(_("%s: a meal plan is refunded from its own ticket.", product.display_name))
                taken = product.meal_credits * qty
                try:
                    partner._consume_meal_credit(
                        amount=taken,
                        pos_order=line.order_id,
                        tx_type="adjust",
                        product=product,
                        note=_("Plan refunded"),
                    )
                except UserError:
                    raise UserError(
                        _(
                            "%(person)s has already used credits from %(plan)s: %(left)s left, the plan gave "
                            "%(credits)s. A meal officer settles it with a correction.",
                            person=partner.display_name,
                            plan=product.display_name,
                            left=format_credits(self.env, partner.meal_credits_remaining),
                            credits=format_credits(self.env, taken),
                        )
                    ) from None
                continue
            if not (line._his_refunds_credits_of(partner) and line.refunded_orderline_id._his_is_credit_meal()):
                continue
            back = line._his_credits_taken_back(qty)
            if not back:
                continue
            partner._add_meal_credits(
                credits=back,
                date_end=False,
                tx_type="adjust",
                pos_order=line.order_id,
                note=_("Meal refunded"),
            )

    def _his_credits_taken_back(self, qty):
        """Ce que le ticket d'origine a vraiment pris en credits pour cet article (pas le repas sur
        l'avance, pas le cout du jour), moins ce que ses remboursements ont deja rendu."""
        self.ensure_one()
        origin = self.refunded_orderline_id.sudo()
        Ledger = self.env["his.meal.transaction"].sudo()
        taken = -sum(
            Ledger.search(
                [
                    ("pos_order_id", "=", origin.order_id.id),
                    ("product_id", "=", self.product_id.id),
                    ("type", "=", "consume"),
                ]
            ).mapped("credits")
        )
        given = sum(
            Ledger.search(
                [
                    ("pos_order_id", "in", (origin.refund_orderline_ids - self).order_id.ids),
                    ("type", "=", "adjust"),
                    ("credits", ">", 0),
                ]
            ).mapped("credits")
        )
        return max(0.0, min(self.product_id.meal_credit_cost * qty, taken - given))

    def _his_refunds_credits_of(self, partner):
        """Ce remboursement porte sur une ligne de `partner`, du meme article, dont les credits ont
        vraiment bouge, et ne rend pas plus que cette ligne (remboursements precedents compris)."""
        self.ensure_one()
        origin = self.refunded_orderline_id.sudo()
        if not origin or origin.product_id != self.product_id or origin.order_id.partner_id.id != partner.id:
            return False
        Ledger = self.env["his.meal.transaction"].sudo()
        if not Ledger.search_count([("pos_order_id", "=", origin.order_id.id)], limit=1):
            return False
        earlier = origin.refund_orderline_ids.filtered(
            lambda r: r != self and Ledger.search_count([("pos_order_id", "=", r.order_id.id)], limit=1)
        )
        if float_compare(-sum(earlier.mapped("qty")) - self.qty, origin.qty, precision_digits=3) > 0:
            raise UserError(_("%s: this ticket was already refunded.", self.full_product_name))
        return True

    def _his_meal_price_paid(self):
        """What the student hands over for one of these, discount included.

        A separate method rather than an expression inside the filter because
        this is the whole definition of "free meal" and it deserves a name a
        reader can grep for. Any other way of making a line cost nothing - a
        pricelist at zero, a future discount field - should land here too.
        """
        self.ensure_one()
        return self.price_unit * (1.0 - (self.discount or 0.0) / 100.0)

    def _his_is_credit_meal(self):
        """A meal the student eats on credits rather than pays for.

        A meal is any product carrying a credit cost - the mirror of how a plan
        is any product granting credits. It used to be the one product named on
        the till's pos.config, which meant a shop served exactly one meal and a
        shop with the field empty served none.

        The credit meal is the free one. The same product sold at its real price
        is a paying customer and must not touch anyone's balance.

        What counts is what the student actually pays, not the price printed on
        the line: this read `price_unit` alone until a test walked a meal out of
        the restaurant on a 100% discount. The discount button is on every till,
        needs no developer console, and left the meal ledger empty - so the food
        was gone and nothing anywhere counted it.

        The till's `isServedOnMealCredits` (static/src/app/pos_order.js) asks
        the same question to decide which screen to show; this one decides what
        the credits do.
        """
        self.ensure_one()
        return self.product_id.meal_credit_cost > 0 and float_is_zero(
            self._his_meal_price_paid(), precision_rounding=self.order_id.currency_id.rounding
        )
