from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare

# Credits move in halves. Two decimals is one more than the scheme needs, which
# leaves room for a future third of a credit without touching the columns.
CREDIT_PRECISION = 2

# How many meals a subscriber may take on an empty card before the till refuses.
# A count of meals, not a number of credits, taken off the next top-up. Off
# since 2026-10-14 (catering: no meal without credits); the machinery stays so
# that a debt run up before then is still settled, and so the advance can be
# switched back on from Settings > Technical > System Parameters.
ALLOWANCE_PARAM = "his_meal_management.allowance_meals"

# Put in the context by the code that writes the ledger line. An object, not a
# JSON value: an RPC context cannot carry it.
LEDGER = object()


class HisMealSubscription(models.Model):
    """One purchase of one meal plan by one student.

    The plan (product) is the offer; this is what the student actually bought,
    with its own validity window and its own counters.
    """

    _name = "his.meal.subscription"
    _description = "Meal Subscription"
    _order = "date_end, id"

    partner_id = fields.Many2one(
        "res.partner",
        string="Person",
        required=True,
        index=True,
        ondelete="restrict",
    )
    # Empty on a manual correction: those credits come from an officer's
    # decision, not from a plan the student bought.
    product_id = fields.Many2one(
        "product.product",
        string="Meal Plan",
        ondelete="restrict",
    )
    pos_order_id = fields.Many2one("pos.order", string="Purchase Order", readonly=True)
    date_start = fields.Date(required=True, default=fields.Date.context_today)
    # Not required: empty means the credits never expire, which is now the
    # normal case. A plan with meal_validity_days = 0 lands here as False.
    date_end = fields.Date(
        help="Leave empty for credits that never expire.",
    )

    # Decimal, because a 300 DA meal costs half a credit. Every amount this
    # module moves is a multiple of 0.5, and halves are exact in binary
    # floating point, so no sequence of grants and meals can drift.
    credits_total = fields.Float(required=True, readonly=True, digits=(16, 2))
    credits_used = fields.Float(default=0.0, readonly=True, digits=(16, 2))
    credits_remaining = fields.Float(
        compute="_compute_credits_remaining",
        store=True,
        readonly=True,
        digits=(16, 2),
    )
    state = fields.Selection(
        [
            ("active", "Active"),
            ("exhausted", "Exhausted"),
            ("expired", "Expired"),
            ("cancelled", "Cancelled"),
        ],
        compute="_compute_state",
        store=True,
        index=True,
        readonly=False,
    )
    transaction_ids = fields.One2many(
        "his.meal.transaction",
        "subscription_id",
        readonly=True,
    )

    # The heart of the safety story: a negative balance is rejected by Postgres
    # itself, so no bug, race or manual write anywhere in Odoo can produce one.
    _credits_within_bounds = models.Constraint(
        "CHECK (credits_used >= 0 AND credits_used <= credits_total)",
        "A subscription cannot use fewer than zero or more credits than it was sold.",
    )
    _credits_total_positive = models.Constraint(
        "CHECK (credits_total > 0)",
        "A subscription must carry at least one credit.",
    )
    # NULL date_end makes this comparison NULL, which a CHECK accepts - so a
    # never-expiring subscription passes without needing its own clause.
    _dates_ordered = models.Constraint(
        "CHECK (date_end >= date_start)",
        "A subscription cannot end before it starts.",
    )

    @api.constrains("partner_id")
    def _check_meal_holder_is_registered(self):
        """Same gate as the card, from the other side.

        A card is not the only way into the wallet: selling a plan at the POS
        creates a subscription straight from the order's customer. Without this,
        a cashier picking any contact would open a balance on someone outside
        the referential - the hole the card constraint closes, reopened.
        """
        for sub in self:
            if not sub.partner_id.sudo().his_person_ids:
                raise ValidationError(
                    _(
                        "%s has no person record, so no meal credits can be held.\n\nSell the plan "
                        "to a registered person, or have them registered in the People register "
                        "first.",
                        sub.partner_id.display_name,
                    )
                )

    @api.depends("credits_total", "credits_used")
    def _compute_credits_remaining(self):
        for sub in self:
            sub.credits_remaining = sub.credits_total - sub.credits_used

    @api.depends("credits_remaining", "date_start", "date_end")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        # Called by hand (the nightly cron), the assignments below go through write().
        for sub in self.with_context(his_meal_ledger=LEDGER):
            if sub.state == "cancelled":
                continue
            if float_compare(sub.credits_remaining, 0.0, CREDIT_PRECISION) <= 0:
                sub.state = "exhausted"
            elif sub.date_end and sub.date_end < today:
                sub.state = "expired"
            else:
                sub.state = "active"

    def _is_usable(self, on_date):
        self.ensure_one()
        return (
            self.state != "cancelled"
            and float_compare(self.credits_remaining, 0.0, CREDIT_PRECISION) > 0
            and self.date_start <= on_date
            # No end date means it never stops being usable.
            and (not self.date_end or on_date <= self.date_end)
        )

    def _his_raise_outside_ledger(self):
        raise UserError(
            _(
                "Meal credits change only through a sale, a meal, the Cancel button or the Correct Credits "
                "wizard, which log them."
            )
        )

    @api.model_create_multi
    def create(self, vals_list):
        self.check_access("create")
        if self.env.context.get("his_meal_ledger") is not LEDGER:
            self._his_raise_outside_ledger()
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_never(self):
        self._his_raise_outside_ledger()

    def write(self, vals):
        """The counters move only through the ledger, whoever asks.

        `readonly=True` above is display only: an officer holds write access
        here (to cancel). The same goes for who owns the credits, whether they
        count and until when: each of those changes a balance. Refused even in
        sudo (his.person forwards a caller's values to the partner in sudo):
        the legitimate writers, `_consume_meal_credit` and `action_cancel`, say
        so explicitly.
        """
        if self.env.context.get("his_meal_ledger") is not LEDGER:
            if {
                "credits_total",
                "credits_used",
                "credits_remaining",
                "state",
                "date_start",
                "date_end",
            } & vals.keys():
                self._his_raise_outside_ledger()
            if {"partner_id", "product_id", "pos_order_id"} & vals.keys():
                raise UserError(
                    _("A subscription stays on the person it was sold to: move credits with two corrections.")
                )
        return super().write(vals)

    def action_cancel(self):
        for sub in self.filtered(lambda s: s.state != "cancelled"):
            partner = sub.partner_id.sudo()
            before = partner.meal_credits_remaining
            sub.with_context(his_meal_ledger=LEDGER).write({"state": "cancelled"})
            partner.invalidate_recordset(["meal_credits_remaining", "meal_active_plan"])
            partner._log_meal_transaction(
                tx_type="adjust",
                # What the person loses: nothing if those credits had already expired.
                credits=partner.meal_credits_remaining - before,
                subscription=sub,
                product=sub.product_id,
                note=_("Subscription cancelled"),
            )

    @api.model
    def _cron_expire_subscriptions(self):
        """Refresh `state` so lists and filters show reality.

        Consumption does not rely on this: `_consume_meal_credit` checks the
        dates directly, so a missed cron run can never let an expired plan be
        eaten. This only keeps the displayed state honest.
        """
        stale = self.search(
            [
                ("state", "=", "active"),
                ("date_end", "<", fields.Date.context_today(self)),
            ]
        )
        stale._compute_state()
