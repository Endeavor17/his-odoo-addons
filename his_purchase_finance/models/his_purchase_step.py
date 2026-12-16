# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Journal des etapes d'un dossier d'achat (separation des taches, 2026-12-09).

Chaque etape controlee laisse une ligne : qui, quand, quelle decision. Les
paires incompatibles (une personne ne fait pas les deux sur le meme dossier)
sont listees ici, en un seul endroit.
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .common import is_finance_staff

STEPS = [
    ("request_approved", "Request Approved"),
    ("supplier_created", "Supplier Created"),
    ("supplier_validated", "Supplier File Validated"),
    ("bank_entered", "Bank Account Entered"),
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
        ("order_created", "service_done"),
        ("service_done", "bill_checked"),
        ("request_approved", "order_validated"),
        ("request_approved", "payment_posted"),
        ("quote_approved", "order_validated"),
        ("quote_approved", "payment_posted"),
    ]
)
# Paires avec payment_posted levees quand une autre personne cosigne le paiement.
COSIGN_WAIVED = {"order_validated", "request_approved", "quote_approved"}

# Qui peut faire une etape : nomme dans le message de blocage.
STEP_GROUPS = {
    "request_approved": "purchase.group_purchase_user",
    "supplier_validated": "his_purchase_finance.group_finance",
    "bank_trusted": "account.group_validate_bank_account",
    "quote_approved": "his_purchase.group_purchase_director",
    "order_created": "purchase.group_purchase_user",
    "order_validated": "his_purchase_finance.group_finance",
    "receipt_validated": "stock.group_stock_user",
    "service_done": "his_purchase.group_requester",
    "bill_checked": "his_purchase_finance.group_finance",
    "payment_cosigned": "his_purchase.group_purchase_director",
    "payment_posted": "his_purchase_finance.group_finance_head",
}
# Une decision qui n'aboutit pas (refus, mise en attente) ne compte pas comme une etape faite.
COUNTED = ("done", "approved", "released")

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
    # Etape faite au titre d'un interim : revue par le titulaire a son retour.
    standin_id = fields.Many2one("his.standin", string="Stand-In Record", readonly=True, index="btree_not_null")
    standin_for_id = fields.Many2one("res.users", string="Done As Stand-In For", readonly=True)

    @api.model
    def _his_log(self, step, records, decision="done", reason=False):
        """Une ligne pour `step` sur `records` ; rien en superutilisateur ni interrupteur coupe."""
        if not self._his_active(*records):
            return self.browse()
        vals = {"step": step, "user_id": self.env.user.id, "decision": decision, "reason": reason}
        cash = any(r._name == "account.payment" and r.journal_id.type == "cash" for r in records)
        standin = self._his_standin_for(step, self.env.user, cash=cash)
        if standin:
            vals.update(standin_id=standin.id, standin_for_id=standin.holder_id.id)
        for record in records:
            vals[LINKS[record._name]] = record.id
        return self.sudo().create(vals).with_env(self.env)

    @api.model
    def _his_confirming(self, *records):
        """L'interrupteur de la societe des pieces, jamais celui de la societe affichee.

        Un tiers ou un compte bancaire sans societe est partage : une seule societe de
        l'utilisateur sous controle suffit.
        """
        companies = self.env["res.company"].sudo()
        for record in records:
            if "company_id" in record._fields:
                companies |= record.sudo().company_id
        return any((companies or self.env.user.sudo().company_ids).mapped("his_finance_confirms"))

    @api.model
    def _his_active(self, *records):
        return not self.env.su and self._his_confirming(*records)

    @api.model
    def _his_check(self, step, record, user=None, cash=False):
        """Refuse `step` si `user` (l'utilisateur courant par defaut) a deja fait une etape incompatible du dossier."""
        if not self._his_active(record):
            return
        user = user or self.env.user
        conflicts = self.browse()
        file_steps = self._his_file_steps(record).sudo()
        for line in file_steps:
            if line.decision not in COUNTED or frozenset((line.step, step)) not in INCOMPATIBLE:
                continue
            if step == "payment_posted" and line.step in COSIGN_WAIVED:
                continue  # leve par une cosignature : decide au paiement
            conflicts |= line
        mine = conflicts.filtered(lambda line: line.user_id == user)
        if mine:
            # Les autres personnes bloquees sur ce dossier ne sont pas proposees.
            self._his_raise(mine[0].step, mine[0].date, step, record, exclude=conflicts.user_id, user=user)
        # Un interimaire ne fait jamais deux etapes d'un meme dossier (grille du 2026-12-09).
        done = file_steps.filtered(lambda line: line.user_id == user and line.decision in COUNTED and line.step != step)
        if done and (self._his_standin_for(step, user, cash=cash) or done.standin_id):
            labels = dict(self._fields["step"]._description_selection(self.env))
            users = self._his_users_for(step, record) - user
            raise UserError(
                _(
                    "A stand-in never does two steps of the same file: %(user)s already did “%(done)s” here "
                    "(%(date)s). Another person must do “%(step)s”. Can act: %(users)s.",
                    user=user.name,
                    done=labels[done[0].step],
                    date=fields.Datetime.to_string(fields.Datetime.context_timestamp(self, done[0].date)),
                    step=labels[step],
                    users=", ".join(users[:5].mapped("name")) or _("nobody else holds this right"),
                )
            )

    @api.model
    def _his_standin_for(self, step, user, cash=False):
        """L'interim actif qui donne a `user` le droit de faire `step` ; vide si ce droit est le sien."""
        Standin = self.env["his.standin"].sudo()
        xmlid = STEP_GROUPS.get(step, "")
        if cash and step == "payment_posted":
            xmlid = "his_purchase_finance.group_finance"  # les caisses paient sans le Responsable Finance
        group = self.env.ref(xmlid, raise_if_not_found=False)
        if not group:
            return Standin
        user = user.sudo()
        job = user.employee_ids[:1].job_id
        own = (job._his_groupes_du_poste() if job else self.env["res.groups"]) | (
            user.group_ids - user.role_ids_du_poste
        )
        if group in own | own.all_implied_ids:
            return Standin  # son poste ou une derogation : pas un interim
        # L'etat « actif » donne les droits, pas les dates : la tache du jour le termine.
        for record in Standin.search([("standin_id", "=", user.id), ("state", "=", "active")]):
            granted = record.role_ids.group_ids
            if group in granted | granted.all_implied_ids:
                return record
        return Standin

    @api.model
    def _his_raise_finance_head(self):
        users = self._his_users_for("payment_posted")
        raise UserError(
            _(
                "Only the Finance Head posts supplier payments. Can act: %(users)s.",
                users=", ".join(users[:5].mapped("name")) or _("nobody else holds this right"),
            )
        )

    @api.model
    def _his_check_waived(self, record, cosigner, user=None):
        """Paiement : les paires levees par cosignature ne le sont que si une autre personne a cosigne."""
        user = user or self.env.user
        if not self._his_active(record) or (cosigner and cosigner != user):
            return
        for line in self._his_file_steps(record).sudo():
            if line.user_id == user and line.step in COSIGN_WAIVED and line.decision in COUNTED:
                self._his_raise(line.step, line.date, "payment_posted", record, user=user, cosign_hint=True)

    @api.model
    def _his_raise(self, done, date, step, record=None, exclude=None, user=None, cosign_hint=False):
        labels = dict(self._fields["step"]._description_selection(self.env))
        user = user or self.env.user
        users = self._his_users_for(step, record) - (exclude or self.env["res.users"]) - user
        args = {
            "done": labels[done],
            "date": fields.Datetime.to_string(fields.Datetime.context_timestamp(self, date)),
            "step": labels[step],
            "users": ", ".join(users[:5].mapped("name")) or _("nobody else holds this right"),
            "user": user.name,
        }
        if user == self.env.user:
            message = _(
                "You already did “%(done)s” on this file (%(date)s): another person must do “%(step)s”. "
                "Can act: %(users)s.",
                **args,
            )
        else:
            message = _(
                "%(user)s already did “%(done)s” on this file (%(date)s): another person must do “%(step)s”. "
                "Can act: %(users)s.",
                **args,
            )
        if cosign_hint:
            message += " " + _("Or the executive director co-signs the payment.")
        raise UserError(message)

    @api.model
    def _his_users_for(self, step, record=None):
        """Les comptes actifs qui ont le droit de faire `step`, sauf l'utilisateur courant."""
        if step == "service_done" and record is not None and record._name == "purchase.order":
            # Le service se confirme par le departement de la demande (voir _his_may_certify_service).
            requests = record.sudo()._his_requests()
            users = requests.requester_user_id | requests.department_id.manager_id.user_id
            if not requests:
                users = self.env.ref("purchase.group_purchase_manager").sudo().all_user_ids
            return users.filtered(lambda u: u.active and not u.share) - self.env.user
        group = self.env.ref(STEP_GROUPS.get(step, ""), raise_if_not_found=False)
        if not group:
            return self.env["res.users"]
        users = group.sudo().all_user_ids.filtered(lambda u: u.active and not u.share) - self.env.user
        if step == "receipt_validated":
            users = users.filtered(lambda u: not u.has_group("his_purchase_finance.group_finance"))
        elif step in ("request_approved", "order_created"):
            # La Finance implique Utilisateur Achats, mais n'achete pas.
            users = users.filtered(lambda u: not is_finance_staff(u))
        return users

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
            # invoice_ids : le lien existe avant tout lettrage (Odoo 18+)
            bills = (record.invoice_ids | record.reconciled_bill_ids).filtered(
                lambda m: m.is_purchase_document(include_receipts=True)
            )
        orders |= bills.invoice_line_ids.purchase_line_id.order_id
        requests = record if record._name == "his.purchase.request" else self.env["his.purchase.request"].sudo()
        for order in orders:
            requests |= order._his_requests()
        bills |= orders.invoice_ids
        payments = bills.matched_payment_ids | bills.reconciled_payment_ids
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
STEP_READERS = "purchase.group_purchase_user,his_purchase_finance.group_finance,his_purchase.group_purchase_director"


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
