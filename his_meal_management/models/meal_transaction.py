from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .meal_subscription import LEDGER


class HisMealTransaction(models.Model):
    """Append-only ledger. One line per credit granted, eaten or corrected.

    Nothing in this module changes a balance without writing here, and nothing
    in the interface can edit or delete a line once written.
    """

    _name = "his.meal.transaction"
    _description = "Meal Credit Transaction"
    _order = "date desc, id desc"

    partner_id = fields.Many2one(
        "res.partner",
        string="Person",
        required=True,
        index=True,
        ondelete="restrict",
    )
    card_id = fields.Many2one("his.meal.card", string="Card", ondelete="set null")
    subscription_id = fields.Many2one(
        "his.meal.subscription",
        string="Subscription",
        index=True,
        ondelete="set null",
    )
    type = fields.Selection(
        [
            ("purchase", "Plan Purchase"),
            ("consume", "Meal Served"),
            ("adjust", "Correction"),
            # A meal served on an empty card, against the allowance every
            # subscriber carries. It has no subscription behind it - that is
            # the whole point - and what it cost is taken off the next top-up.
            ("allowance", "Allowance Meal"),
        ],
        required=True,
        index=True,
    )
    credits = fields.Float(
        required=True,
        digits=(16, 2),
        help="Signed: +25 for a purchase, -1 for a 600 DA meal, -0.5 for a 300 DA one.",
    )
    balance_after = fields.Float(
        required=True,
        digits=(16, 2),
        help="The student's total usable credits right after this line.",
    )
    product_id = fields.Many2one("product.product", string="Plan / Meal", ondelete="set null")
    pos_order_id = fields.Many2one("pos.order", string="POS Order", ondelete="set null")
    session_id = fields.Many2one("pos.session", string="POS Session", ondelete="set null")
    config_id = fields.Many2one("pos.config", string="Point of Sale", ondelete="set null")
    user_id = fields.Many2one(
        "res.users",
        string="Operator",
        required=True,
        default=lambda self: self.env.user,
    )
    date = fields.Datetime(required=True, default=fields.Datetime.now, index=True)
    note = fields.Char()

    @api.model_create_multi
    def create(self, vals_list):
        # A line is written by the code that moves the credits, never on its own.
        self.check_access("create")
        if self.env.context.get("his_meal_ledger") is not LEDGER:
            raise UserError(_("Meal transactions are written by the operation they record, never by hand."))
        return super().create(vals_list)

    # Journal en append-only : write() refuse volontairement toute ecriture et
    # n'appelle donc jamais super() (d'ou le disable method-required-super).
    def write(self, vals):  # pylint: disable=method-required-super
        raise UserError(_("Meal transactions are a permanent record and cannot be edited. Post a correction instead."))

    @api.ondelete(at_uninstall=False)
    def _unlink_never(self):
        raise UserError(_("Meal transactions are a permanent record and cannot be deleted."))
