# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Journal des etapes d'un dossier d'achat (separation des taches, 2026-12-09).

Chaque etape controlee laisse une ligne : qui, quand, quelle decision. Les
paires incompatibles (une personne ne fait pas les deux sur le meme dossier)
sont listees ici, en un seul endroit.
"""

from odoo import api, fields, models

STEPS = [
    ("request_approved", "Request Approved"),
    ("supplier_created", "Supplier Created"),
    ("supplier_validated", "Supplier File Validated"),
    ("bank_trusted", "Bank Account Trusted"),
    ("quote_approved", "Quote Approved by the Director"),
    ("order_created", "Order Created"),
    ("order_validated", "Order Validated"),
    ("receipt_validated", "Receipt Validated"),
    ("service_done", "Service Done Confirmed"),
    ("bill_checked", "Bill Checked"),
    ("payment_cosigned", "Payment Co-Signed"),
    ("payment_posted", "Payment Posted"),
]

# Une meme personne ne fait pas les deux etapes d'une paire sur un dossier.
INCOMPATIBLE = frozenset(
    frozenset(pair)
    for pair in [
        ("order_created", "order_validated"),
        ("order_created", "receipt_validated"),
        ("order_created", "bill_checked"),
        ("order_validated", "bill_checked"),
        ("order_validated", "payment_posted"),
        ("bill_checked", "payment_posted"),
        ("receipt_validated", "bill_checked"),
        ("request_approved", "order_validated"),
        ("request_approved", "payment_posted"),
        ("quote_approved", "order_validated"),
        ("quote_approved", "payment_posted"),
    ]
)
# Paires avec payment_posted levees quand une autre personne cosigne le paiement.
COSIGN_WAIVED = {"order_validated", "request_approved", "quote_approved"}

# Modele lie -> champ de la ligne du journal.
LINKS = {
    "his.purchase.request": "request_id",
    "purchase.order": "order_id",
    "stock.picking": "picking_id",
    "account.move": "move_id",
    "account.payment": "payment_id",
    "res.partner": "partner_id",
    "res.partner.bank": "bank_id",
}


class HisPurchaseStep(models.Model):
    _name = "his.purchase.step"
    _description = "Purchase File Step"
    _order = "date desc, id desc"

    step = fields.Selection(STEPS, required=True, readonly=True)
    user_id = fields.Many2one("res.users", string="Done By", required=True, readonly=True, index=True)
    date = fields.Datetime(default=fields.Datetime.now, required=True, readonly=True)
    decision = fields.Selection(
        [
            ("done", "Done"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("on_hold", "On Hold"),
            ("released", "Released"),
        ],
        default="done",
        required=True,
        readonly=True,
    )
    reason = fields.Text(readonly=True)
    # Le journal survit aux pieces : jamais de cascade.
    request_id = fields.Many2one("his.purchase.request", string="Request", index=True, ondelete="set null")
    order_id = fields.Many2one("purchase.order", string="Purchase Order", index=True, ondelete="set null")
    picking_id = fields.Many2one("stock.picking", string="Receipt", index=True, ondelete="set null")
    move_id = fields.Many2one("account.move", string="Bill", index=True, ondelete="set null")
    payment_id = fields.Many2one("account.payment", string="Payment", index=True, ondelete="set null")
    partner_id = fields.Many2one("res.partner", string="Supplier", index=True, ondelete="set null")
    bank_id = fields.Many2one("res.partner.bank", string="Bank Account", index=True, ondelete="set null")

    @api.model
    def _his_log(self, step, records, decision="done", reason=False):
        """Une ligne pour `step` sur `records` ; rien en superutilisateur ni interrupteur coupe."""
        if self.env.su or not self.env.company.his_finance_confirms:
            return self.browse()
        vals = {"step": step, "user_id": self.env.user.id, "decision": decision, "reason": reason}
        for record in records:
            vals[LINKS[record._name]] = record.id
        return self.sudo().create(vals).with_env(self.env)

    @api.model
    def _his_file_steps(self, record):
        """Les lignes du dossier de `record` : demandes, commande, receptions, factures, paiements."""
        record = record.sudo()
        Order = self.env["purchase.order"].sudo()
        orders, bills = Order, self.env["account.move"].sudo()
        if record._name == "his.purchase.request":
            orders = Order.search(
                [
                    "|",
                    ("his_request_id", "in", record.ids),
                    ("order_line.his_request_line_id.request_id", "in", record.ids),
                ]
            )
        elif record._name == "purchase.order":
            orders = record
        elif record._name == "stock.picking":
            orders = record.purchase_id
        elif record._name == "account.move":
            bills = record
        elif record._name == "account.payment":
            bills = record.reconciled_bill_ids
        orders |= bills.invoice_line_ids.purchase_line_id.order_id
        requests = record if record._name == "his.purchase.request" else self.env["his.purchase.request"].sudo()
        for order in orders:
            requests |= order._his_requests()
        bills |= orders.invoice_ids
        payments = bills.reconciled_payment_ids
        if record._name == "account.payment":
            payments |= record
        domain = [
            "|",
            "|",
            "|",
            "|",
            ("request_id", "in", requests.ids),
            ("order_id", "in", orders.ids),
            ("picking_id", "in", orders.picking_ids.ids),
            ("move_id", "in", bills.ids),
            ("payment_id", "in", payments.ids),
        ]
        return self.sudo().search(domain).with_env(self.env)


# L'onglet « Steps » du dossier, sur chaque piece : lu par ceux qui lisent le journal.
STEP_READERS = "purchase.group_purchase_user,group_finance,his_purchase.group_purchase_director"


class HisFileSteps(models.AbstractModel):
    _name = "his.file.steps.mixin"
    _description = "Purchase File Steps Tab"

    his_step_ids = fields.Many2many(
        "his.purchase.step", string="File Steps", compute="_compute_his_step_ids", groups=STEP_READERS
    )

    def _compute_his_step_ids(self):
        Step = self.env["his.purchase.step"]
        for record in self:
            record.his_step_ids = Step._his_file_steps(record) if record.id else Step


class HisPurchaseRequest(models.Model):
    _name = "his.purchase.request"
    _inherit = ["his.purchase.request", "his.file.steps.mixin"]


class PurchaseOrder(models.Model):
    _name = "purchase.order"
    _inherit = ["purchase.order", "his.file.steps.mixin"]


class AccountMove(models.Model):
    _name = "account.move"
    _inherit = ["account.move", "his.file.steps.mixin"]


class AccountPayment(models.Model):
    _name = "account.payment"
    _inherit = ["account.payment", "his.file.steps.mixin"]
