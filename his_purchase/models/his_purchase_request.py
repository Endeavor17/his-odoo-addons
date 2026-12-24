# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Demande d'achat interne : le besoin d'un employe, avant tout fournisseur.

Brouillon -> Soumise (acheteur ; directeur si investissement ; magasinier pour ses
familles, 2026-12-24) -> Approuvee ->
En cours d'achat -> Commandee -> Terminee. Seuls les responsables demandent :
pas d'approbation du chef de departement (reunion du 2026-10-20). Un refus renvoie en brouillon, motif au
fil de discussion. Une fois soumise, seule l'equipe achats la modifie.
"""

from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.misc import format_amount, format_date

from .his_purchase_followup import WEEKEND, add_working_days

# Achat courant : l'acheteur le mene seul. Investissement : le directeur
# l'approuve d'abord (reunion du 2026-10-20, spec 2026-10-20 section 4).
PURCHASE_TYPES = [
    ("usual", "Usual Purchase"),
    ("investment", "Investment"),
]
# Categorie choisie par le demandeur (reponse de la Finance du 2026-12-09) ;
# une immobilisation est un investissement, le reste un achat courant.
PURCHASE_CATEGORIES = [
    ("stock", "Stock (goods, raw materials, supplies)"),
    ("services", "Services (maintenance, rental, fees, training)"),
    ("fixed_assets", "Fixed Assets (equipment, furniture, IT, works)"),
]
CATEGORY_TYPE = {"stock": "usual", "services": "usual", "fixed_assets": "investment"}

STATES = [
    ("draft", "Draft"),
    ("submitted", "Submitted"),
    ("on_hold", "On Hold"),
    ("approved", "Approved"),
    ("sourcing", "Sourcing"),
    ("ordered", "Ordered"),
    ("done", "Done"),
    ("cancel", "Cancelled"),
]
OPEN_STATES = ("submitted", "on_hold", "approved", "sourcing")
# L'approbateur peut approuver ou refuser une demande soumise ou mise en attente.
DECISION_STATES = ("submitted", "on_hold")
# Delais en jours ouvres, valides par Mohamed le 2026-10-15.
DAYS_TO_APPROVE = 2
DAYS_TO_SOURCE = 2
DAYS_TO_ESCALATE = 2
URGENT_DAYS = 5
NUDGE_HOURS = 24
# Champs que le suivi ecrit lui-meme, quel que soit l'etat.
FOLLOWUP_FIELDS = {"his_step", "his_step_since", "his_step_level", "his_reminder_count", "his_is_late"}
# Ecrits par les boutons (sudo) ou l'equipe achats, jamais par le demandeur :
# sinon il approuve son propre brouillon, ou choisit qui approuvera ses commandes.
PROTECTED_FIELDS = {
    "state",
    "approver_id",
    "approved_by_id",
    "approved_on",
    "his_purchase_type",
    "his_last_nudge",
    "his_urgent_alert_sent",
}
# Ecrits par les boutons seulement (en sudo), pour tout le monde, equipe achats comprise.
BUTTON_FIELDS = {"state", "approved_by_id", "approved_on", "his_approved_amount", "his_direct"}
# Article absent du catalogue : seuls les gestionnaires de stock le creent
# (regle MDM, recette P-17). Ils posent l'article sur la ligne, rien d'autre.
CATALOGUE_ACTIVITY_XMLID = "his_purchase.mail_act_catalogue"
CATALOGUE_FIELDS = {"product_id", "product_uom_id"}


class HisPurchaseRequest(models.Model):
    _name = "his.purchase.request"
    _description = "Purchase Request"
    _inherit = ["mail.thread", "mail.activity.mixin", "his.purchase.followup.mixin"]
    _order = "id desc"

    name = fields.Char(string="Reference", default=lambda self: _("New"), readonly=True, copy=False, required=True)
    company_id = fields.Many2one(
        "res.company", string="Company", required=True, default=lambda self: self.env.company, tracking=True
    )
    requester_id = fields.Many2one(
        "hr.employee",
        string="Requester",
        required=True,
        tracking=True,
        default=lambda self: self.env.user.employee_id,
        check_company=True,
    )
    requester_user_id = fields.Many2one(
        "res.users", related="requester_id.user_id", store=True, string="Requester User"
    )
    department_id = fields.Many2one(
        "hr.department",
        string="Department",
        compute="_compute_department_id",
        store=True,
        precompute=True,
        readonly=False,
        tracking=True,
        check_company=True,
    )
    approver_id = fields.Many2one(
        "res.users",
        string="Approver",
        compute="_compute_approver_id",
        store=True,
        precompute=True,
        help="The purchasing officer; the executive director once the request is an investment.",
    )
    his_purchase_type = fields.Selection(
        PURCHASE_TYPES,
        string="Purchase Type",
        tracking=True,
        copy=False,
        help="Set by the purchasing officer. Usual: he handles it alone. Investment: the executive "
        "director approves the request first.",
    )
    his_purchase_category = fields.Selection(
        PURCHASE_CATEGORIES,
        string="Purchase Category",
        tracking=True,
        help="Chosen first by the requester. Fixed assets go to the executive director as an investment.",
    )
    date_required = fields.Date(string="Required By", tracking=True)
    justification = fields.Text(string="Justification")
    line_ids = fields.One2many("his.purchase.request.line", "request_id", string="Lines", copy=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    estimated_amount = fields.Monetary(string="Estimated Amount", compute="_compute_estimated_amount", store=True)
    # Procedure Finance, etape 1 : taxes estimees et TTC, niveau de priorite.
    estimated_tax = fields.Monetary(string="Estimated Taxes", compute="_compute_estimated_amount", store=True)
    estimated_amount_total = fields.Monetary(
        string="Estimated Total (incl. tax)", compute="_compute_estimated_amount", store=True
    )
    priority = fields.Selection([("0", "Normal"), ("1", "Urgent")], string="Priority", default="0", tracking=True)
    state = fields.Selection(STATES, string="Status", default="draft", required=True, tracking=True, copy=False)
    user_id = fields.Many2one(
        "res.users", string="Purchasing Officer", tracking=True, copy=False, domain=[("share", "=", False)]
    )
    approved_by_id = fields.Many2one("res.users", string="Approved By", readonly=True, copy=False)
    approved_on = fields.Datetime(string="Approved On", readonly=True, copy=False)
    his_approved_amount = fields.Monetary(
        string="Amount Approved by the Director",
        readonly=True,
        copy=False,
        tracking=True,
        help="Estimated amount of the investment when the director approved it. An order more than 20% "
        "above it goes back to the director.",
    )
    order_ids = fields.Many2many(
        "purchase.order", string="Purchase Orders", compute="_compute_order_ids", compute_sudo=True
    )
    order_count = fields.Integer(compute="_compute_order_ids", compute_sudo=True)
    his_last_nudge = fields.Datetime(string="Last Reminder by Requester", readonly=True, copy=False)
    his_urgent_alert_sent = fields.Boolean(string="Urgent Alert Sent", readonly=True, copy=False)
    his_needs_product = fields.Boolean(
        string="Waiting for a Catalogue Item",
        compute="_compute_his_needs_product",
        store=True,
        help="A line describes an item that is not in the catalogue yet: the catalogue team creates it.",
    )

    his_supplier_id = fields.Many2one(
        "res.partner",
        string="Proposed Supplier",
        tracking=True,
        check_company=True,
        help="Proposed by the requester; the purchasing officer makes the order.",
    )
    his_direct = fields.Boolean(
        string="Approved by the Storekeeper", readonly=True, copy=False, help="Approved by its own requester."
    )
    his_direct_state = fields.Selection(
        [("yes", "Direct"), ("no", "Needs the Purchasing Officer")], compute="_compute_his_direct_state"
    )

    his_requester_locked = fields.Boolean(compute="_compute_his_locks")
    his_department_locked = fields.Boolean(compute="_compute_his_locks")

    # ------------------------------------------------------------------
    # Calculs
    # ------------------------------------------------------------------

    @api.depends("requester_id")
    @api.depends_context("uid")
    def _compute_his_locks(self):
        # Le demandeur, c'est l'utilisateur ; son departement, celui de sa
        # fiche. Seule l'equipe achats depose pour un autre. Sans fiche ou
        # sans departement, le champ reste libre (recette 2026-10-28).
        purchasing = self._his_is_purchasing()
        has_employee = bool(self.env.user.employee_id)
        for request in self:
            request.his_requester_locked = not purchasing and has_employee
            request.his_department_locked = not purchasing and bool(request.requester_id.sudo().department_id)

    @api.depends(
        "requester_user_id",
        "his_purchase_category",
        "his_purchase_type",
        "his_supplier_id",
        "line_ids.product_id",
        "line_ids.estimated_price_unit",
    )
    @api.depends_context("uid")
    def _compute_his_direct_state(self):
        """Pour le magasinier seulement : sa demande passe-t-elle sans l'acheteur ?"""
        storekeeper = self.env.user.has_group("his_purchase.group_direct_request")
        for request in self:
            mine = storekeeper and request.requester_user_id == self.env.user
            request.his_direct_state = mine and ("yes" if request._his_may_go_direct() else "no")

    def _his_may_go_direct(self):
        """Achat de stock, chiffre, chez un fournisseur nomme, et de familles ouvertes seulement."""
        self.ensure_one()
        return (
            self.his_purchase_category == "stock"
            and self.his_purchase_type != "investment"
            and bool(self.his_supplier_id and self.line_ids)
            and all(
                line.product_id
                and line.estimated_price_unit > 0
                and line.product_id.categ_id
                and line.product_id.categ_id._his_is_direct_family()
                for line in self.line_ids
            )
        )

    @api.depends("line_ids.product_id")
    def _compute_his_needs_product(self):
        for request in self:
            request.his_needs_product = any(not line.product_id for line in request.line_ids)

    @api.depends("requester_id")
    def _compute_department_id(self):
        for request in self:
            request.department_id = request.requester_id.department_id

    @api.depends(
        "his_purchase_type",
        "company_id",
        "company_id.his_purchase_director_id",
        "company_id.his_purchase_manager_id",
    )
    def _compute_approver_id(self):
        # L'acheteur trie chaque demande ; l'investissement monte au directeur.
        # L'acheteur suit le poste (calcule, non stocke) : hors des dependances.
        for request in self:
            company = request.company_id
            if request.his_purchase_type == "investment":
                request.approver_id = company.his_purchase_director_id
            else:
                request.approver_id = company.his_purchase_officer_id or company.his_purchase_manager_id

    def _his_director_approved(self):
        self.ensure_one()
        return self.his_purchase_type == "investment" and self.state not in ("draft", "submitted", "on_hold", "cancel")

    @api.depends("line_ids.estimated_subtotal", "line_ids.estimated_tax")
    def _compute_estimated_amount(self):
        for request in self:
            request.estimated_amount = sum(request.line_ids.mapped("estimated_subtotal"))
            request.estimated_tax = sum(request.line_ids.mapped("estimated_tax"))
            request.estimated_amount_total = request.estimated_amount + request.estimated_tax

    def _compute_order_ids(self):
        for request in self:
            orders = request.line_ids.purchase_line_ids.order_id
            request.order_ids = orders
            request.order_count = len(orders)

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._his_drop_form_defaults(vals)
            self._his_check_protected(vals)
            if vals.get("his_purchase_category"):
                vals["his_purchase_type"] = CATEGORY_TYPE[vals["his_purchase_category"]]
            self._his_check_department(vals, self.env["hr.employee"].browse(vals.get("requester_id")))
            if vals.get("name", _("New")) == _("New"):
                company = self.env["res.company"].browse(vals.get("company_id")) or self.env.company
                vals["name"] = self.env["ir.sequence"].with_company(company).next_by_code("his.purchase.request") or _(
                    "New"
                )
        requests = super().create(vals_list)
        # Sur le resultat : un default_state du contexte ne passe pas par les valeurs.
        if not self.env.su and any(
            r.state != "draft" or r.approved_by_id or r.approved_on or r.his_approved_amount or r.his_direct
            for r in requests
        ):
            self._his_raise_button_fields()
        return requests

    def write(self, vals):
        self._his_check_protected(vals)
        # La categorie decide du type : meme verrou (directeur, achat commence).
        if vals.get("his_purchase_category") and "his_purchase_type" not in vals:
            vals = dict(vals, his_purchase_type=CATEGORY_TYPE[vals["his_purchase_category"]])
        elif vals.get("his_purchase_type") == "investment" and "his_purchase_category" not in vals:
            vals = dict(vals, his_purchase_category="fixed_assets")
        self._his_check_type_lock(vals)
        self._his_check_fixed_assets_usual(vals)
        for request in self:
            request._his_check_department(vals, request.requester_id)
        # Le fil de discussion (pieces jointes, activites) reste ouvert a tous.
        business = {f for f in vals if f not in FOLLOWUP_FIELDS and not f.startswith(("message_", "activity_"))}
        # Le responsable catalogue passe par le formulaire : ses lignes arrivent
        # en line_ids, et la ligne verifie elle-meme ce qu'il peut y changer.
        if business == {"line_ids"} and self.env.user.has_group("his_purchase.group_catalogue"):
            business = set()
        if business and not self._his_is_purchasing():
            locked = self.filtered(lambda r: r.state != "draft")
            if locked:
                raise UserError(_("%s has been submitted: only the purchasing team can change it now.", locked[0].name))
        # Un achat courant deja approuve qui devient un investissement repart
        # chez le directeur : il n'a rien approuve (revue finale 2026-10-20).
        back_to_director = self.browse()
        if vals.get("his_purchase_type") == "investment":
            back_to_director = self.filtered(lambda r: r.state == "approved" and r.his_purchase_type != "investment")
        res = super().write(vals)
        if back_to_director:
            back_to_director.sudo().write(
                {"state": "submitted", "approved_by_id": False, "approved_on": False, "his_direct": False}
            )
            for request in back_to_director:
                request.sudo().message_subscribe(partner_ids=request.approver_id.partner_id.ids)
        if "state" in vals or "his_purchase_type" in vals:
            self._his_sync_step()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if any(request.state not in ("draft", "cancel") for request in self):
            raise UserError(_("Only draft or cancelled purchase requests can be deleted."))

    # ------------------------------------------------------------------
    # Droits
    # ------------------------------------------------------------------

    def _his_is_purchasing(self):
        return self.env.su or self.env.user.has_group("purchase.group_purchase_user")

    def _his_drop_form_defaults(self, vals):
        """Le formulaire envoie, sur une demande neuve, l'etat par defaut et les
        champs calcules depuis le departement : hors equipe achats, on les
        ignore et le serveur les recalcule (staging 2026-10-19)."""
        if vals.get("state") == "draft":
            del vals["state"]
        if self._his_is_purchasing():
            return
        for field in ("approver_id", "his_purchase_type"):
            vals.pop(field, None)
        for field in PROTECTED_FIELDS & set(vals):
            if not vals[field]:
                del vals[field]

    def _his_check_fixed_assets_usual(self, vals):
        """Une immobilisation est un investissement : seul le directeur en fait un achat courant."""
        if vals.get("his_purchase_type") != "usual" or self.env.su:
            return
        if self.env.user.has_group("his_purchase.group_purchase_director"):
            return
        category = vals.get("his_purchase_category")
        if category == "fixed_assets" or (not category and "fixed_assets" in self.mapped("his_purchase_category")):
            raise UserError(
                _("A fixed-assets request is an investment: only the executive director can make it usual.")
            )

    def _his_check_type_lock(self, vals):
        """Investissement approuve par le directeur : lui seul le requalifie
        (2026-10-20), sinon le plafond de 20 % ne protegerait rien."""
        if "his_purchase_type" not in vals or self.env.su:
            return
        if self.env.user.has_group("his_purchase.group_purchase_director"):
            return
        locked = self.filtered(
            lambda r: r._his_director_approved() and r.his_purchase_type != vals["his_purchase_type"]
        )
        if locked:
            raise UserError(
                _(
                    "%s was approved by the director as an investment: only the director can change its type.",
                    locked[0].name,
                )
            )
        # Des commandes existent deja : elles ont ete approuvees sous l'ancien type.
        started = self.filtered(
            lambda r: r.state in ("sourcing", "ordered", "done") and r.his_purchase_type != vals["his_purchase_type"]
        )
        if started:
            raise UserError(
                _(
                    "%s is already being purchased: its type can no longer change. Ask the executive director.",
                    started[0].name,
                )
            )

    def _his_raise_button_fields(self):
        raise AccessError(_("The status and the approval of a request change through its buttons only."))

    def _his_check_protected(self, vals):
        if BUTTON_FIELDS & set(vals) and not self.env.su:
            self._his_raise_button_fields()
        protected = PROTECTED_FIELDS & set(vals)
        if protected and not self._his_is_purchasing():
            raise AccessError(_("Only the purchasing team can set: %s.", ", ".join(sorted(protected))))

    def _his_check_department(self, vals, requester):
        """Le departement decide de l'approbateur et du domaine (recette P-07) :
        hors equipe achats, c'est celui du demandeur."""
        if "department_id" not in vals or self._his_is_purchasing():
            return
        if "requester_id" in vals:
            requester = self.env["hr.employee"].browse(vals["requester_id"])
        # Fiche sans departement : le demandeur le choisit lui-meme.
        if not requester.sudo().department_id:
            return
        if (vals["department_id"] or False) != (requester.sudo().department_id.id or False):
            raise AccessError(_("Only the purchasing team can file a request for another department."))

    def _his_check_requester(self):
        for request in self:
            if request.requester_user_id != self.env.user and not self._his_is_purchasing():
                raise AccessError(_("Only the requester or the purchasing team can do this on %s.", request.name))

    def _his_check_approver(self):
        user = self.env.user
        for request in self:
            director = user.has_group("his_purchase.group_purchase_director")
            if request.his_purchase_type == "investment":
                allowed = self.env.su or director
            else:
                # his_direct ne se pose qu'a l'envoi : une demande deja chez l'acheteur y reste.
                direct = request.his_direct and request.his_direct_state == "yes"
                allowed = self._his_is_purchasing() or director or direct
            if not allowed:
                raise AccessError(
                    _(
                        "%(request)s can only be approved by %(approver)s.",
                        request=request.name,
                        approver=request.approver_id.name or _("the purchasing team"),
                    )
                )

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_submit(self):
        self._his_check_requester()
        for request in self:
            if request.state != "draft":
                raise UserError(_("%s is not a draft.", request.name))
            missing = []
            if not request.his_purchase_category:
                missing.append(_("Purchase Category"))
            if not request.justification:
                missing.append(_("Justification"))
            if not request.date_required:
                missing.append(_("Required By"))
            if not request.line_ids:
                missing.append(_("at least one line"))
            if missing:
                raise ValidationError(
                    _("To submit %(request)s, fill in: %(fields)s.", request=request.name, fields=", ".join(missing))
                )
            if request.date_required < fields.Date.context_today(request):
                raise ValidationError(_("The required date of %s is in the past.", request.name))
            if not request.approver_id:
                raise UserError(
                    _(
                        "%s has no approver: set a head on the department, or an executive director in the Purchase settings.",
                        request.name,
                    )
                )
        direct = self.filtered(lambda r: r.his_direct_state == "yes")
        (self - direct).sudo().write({"state": "submitted", "his_direct": False})
        # Approuvee dans la foulee : pas de courriel « a approuver » a l'acheteur.
        direct.sudo().with_context(mail_activity_quick_update=True).write({"state": "submitted", "his_direct": True})
        for request in self:
            request.sudo().message_subscribe(partner_ids=request.approver_id.partner_id.ids)
        direct._his_approve_direct()
        return True

    def _his_approve_direct(self):
        """Le magasinier approuve sa propre demande ; l'acheteur est prevenu et passe la commande (2026-12-24)."""
        for request in self:
            request.action_approve()
            officer = request.user_id or request.company_id.his_purchase_manager_id
            request.sudo()._his_notify(officer, lambda r, name=self.env.user.name: r._his_text_direct(name))

    def _his_text_direct(self, user_name):
        items = ", ".join(
            "%s x %s %s" % (line.product_id.name, f"{line.product_qty:g}", line.product_uom_id.name)
            for line in self.line_ids
        )
        return _(
            "%(user)s approved %(request)s directly: %(items)s. Supplier: %(supplier)s. Estimated total: %(total)s.",
            user=user_name,
            request=self.name,
            items=items,
            supplier=self.his_supplier_id.name,
            total=format_amount(self.env, self.estimated_amount_total, self.currency_id),
        )

    def action_approve(self):
        self._his_check_approver()
        for request in self:
            if request.state not in DECISION_STATES:
                raise UserError(_("%s is not waiting for approval.", request.name))
            if not request.his_purchase_type:
                raise UserError(_("Set the purchase type of %s first: usual purchase or investment.", request.name))
            officer = request.user_id or request.company_id.his_purchase_officer_id
            investment = request.his_purchase_type == "investment"
            request.sudo().write(
                {
                    "state": "approved",
                    "approved_by_id": self.env.user.id,
                    "approved_on": fields.Datetime.now(),
                    "user_id": officer.id,
                    "his_approved_amount": request.estimated_amount if investment else 0,
                }
            )
            if officer:
                request.sudo().message_subscribe(partner_ids=officer.partner_id.ids)
        self.filtered("his_needs_product")._his_ask_catalogue()
        return True

    def _his_ask_catalogue(self):
        """Une ligne decrit un article absent du catalogue : un a-faire pour
        chaque responsable catalogue (2026-10-18), a defaut pour l'acheteur de
        la demande, pour que la ligne n'attende pas en silence."""
        users = self.env.ref("his_purchase.group_catalogue").all_user_ids.filtered(lambda u: u.active and not u.share)
        today = fields.Date.context_today(self)
        for request in self:
            request.sudo()._his_schedule(
                users or request.user_id, lambda r: r._his_text_catalogue(), today, activity=CATALOGUE_ACTIVITY_XMLID
            )

    def _his_text_catalogue(self):
        items = self.line_ids.filtered(lambda line: not line.product_id).mapped("description")
        return _("Create a catalogue item for: %s", ", ".join(items))

    def _his_close_catalogue(self):
        for request in self.filtered(lambda r: not r.his_needs_product):
            request.sudo().activity_feedback([CATALOGUE_ACTIVITY_XMLID], feedback=_("Catalogue item set."))

    def action_open_reject(self):
        self._his_check_approver()
        return {
            "type": "ir.actions.act_window",
            "name": _("Reject Purchase Request"),
            "res_model": "his.purchase.request.reject",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }

    def _his_reject(self, reason):
        self._his_check_approver()
        for request in self:
            if request.state not in DECISION_STATES:
                raise UserError(_("%s is not waiting for approval.", request.name))
            request.sudo().write({"state": "draft", "his_direct": False})
            request.sudo()._his_notify(
                request.requester_user_id, lambda r, name=self.env.user.name: r._his_text_rejected(name, reason)
            )

    def _his_text_rejected(self, user_name, reason):
        return _("Rejected by %(user)s: %(reason)s", user=user_name, reason=reason)

    def action_open_hold(self):
        self._his_check_approver()
        action = self.action_open_reject()
        action["name"] = _("Put Purchase Request on Hold")
        action["context"] = dict(action["context"], default_mode="hold")
        return action

    def _his_hold(self, reason):
        """En attente (procedure Finance, etape 2) : l'approbateur attend une
        information ; pas de relance, il approuve ou refuse ensuite."""
        self._his_check_approver()
        for request in self:
            if request.state != "submitted":
                raise UserError(_("%s is not waiting for approval.", request.name))
            request.sudo().write({"state": "on_hold"})
            request.sudo()._his_notify(
                request.requester_user_id, lambda r, name=self.env.user.name: r._his_text_on_hold(name, reason)
            )

    def _his_text_on_hold(self, user_name, reason):
        return _("Put on hold by %(user)s: %(reason)s", user=user_name, reason=reason)

    def action_cancel(self):
        self._his_check_requester()
        for request in self:
            if request.state in ("ordered", "done"):
                raise UserError(_("%s is already ordered: cancel its purchase orders first.", request.name))
            if request.state not in ("draft", "submitted", "on_hold") and not self._his_is_purchasing():
                raise UserError(_("Ask the purchasing team to cancel %s.", request.name))
        self.sudo().write({"state": "cancel"})
        return True

    def action_draft(self):
        self._his_check_requester()
        if any(request.state != "cancel" for request in self):
            raise UserError(_("Only a cancelled request can be reset to draft."))
        self.sudo().write({"state": "draft", "his_direct": False})
        return True

    def action_open_source(self):
        self.ensure_one()
        if not self._his_is_purchasing():
            raise AccessError(_("Only the purchasing team can source a request."))
        if self.state not in ("approved", "sourcing"):
            raise UserError(_("Only an approved request can be sourced."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Source Purchase Request"),
            "res_model": "his.purchase.request.source",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id, "default_partner_id": self.his_supplier_id.id},
        }

    def action_remind(self):
        """Le demandeur relance celui qui tient sa demande, une fois par 24 h."""
        self.ensure_one()
        self._his_check_requester()
        if self.state not in OPEN_STATES:
            raise UserError(_("Only an open request can be reminded."))
        now = fields.Datetime.now()
        if self.his_last_nudge and now - self.his_last_nudge < timedelta(hours=NUDGE_HOURS):
            raise UserError(_("You already sent a reminder in the last 24 hours."))
        step = self._his_step()
        owner = step["owner"] if step else self.user_id or self.company_id.his_purchase_officer_id
        if not owner:
            raise UserError(_("Nobody holds this request yet: contact the purchasing team."))
        self.sudo().his_last_nudge = now
        user_name = self.env.user.name
        self.sudo()._his_notify(owner, lambda r: r._his_text_nudge(user_name))
        return True

    def _his_text_nudge(self, user_name):
        return _("%(user)s is waiting on %(request)s.", user=user_name, request=self.name)

    def _his_text_urgent(self):
        return _(
            "%(request)s is needed by %(date)s and nothing is ordered yet.",
            request=self.name,
            date=format_date(self.env, self.date_required),
        )

    def _his_text_urgent_label(self):
        return _("Urgent: %s needed soon", self.name)

    def action_view_orders(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("purchase.purchase_rfq")
        action["domain"] = [("id", "in", self.order_ids.ids)]
        action["context"] = {"create": False}
        return action

    # ------------------------------------------------------------------
    # Avancement d'apres les commandes
    # ------------------------------------------------------------------

    def _his_update_progress(self):
        for request in self.filtered(lambda r: r.state in ("sourcing", "ordered", "done")):
            covered = all(line.qty_ordered >= line.product_qty for line in request.line_ids)
            if not covered:
                state = "sourcing"
            else:
                # Terminee quand tout le materiel est recu ; un service n'a rien a recevoir.
                lines = request.line_ids.purchase_line_ids.filtered(
                    lambda p: p.order_id.state == "purchase" and p.product_id.type != "service"
                )
                received = all(p.qty_received >= p.product_qty for p in lines)
                state = "done" if received else "ordered"
            if state != request.state:
                request.sudo().state = state

    # ------------------------------------------------------------------
    # Suivi
    # ------------------------------------------------------------------

    def _his_step(self):
        self.ensure_one()
        manager, director = self._his_company_people(self.company_id)
        since = self.his_step_since or fields.Date.context_today(self)
        if self.state == "submitted":
            owner = self.approver_id
            # Cle distincte : passer en investissement change l'etape, donc l'a-faire.
            return {
                "key": "request_director" if self.his_purchase_type == "investment" else "request_approve",
                "label": _("Approve purchase request %s", self.name),
                "owner": owner,
                "due": add_working_days(since, DAYS_TO_APPROVE),
                "chain": [] if self.his_purchase_type == "investment" else [(DAYS_TO_ESCALATE, manager - owner)],
            }
        if self.state == "approved":
            owner = self.user_id or manager
            return {
                "key": "request_source",
                "label": _("Source purchase request %s", self.name),
                "owner": owner,
                "due": add_working_days(since, DAYS_TO_SOURCE),
                # Un achat courant ne monte jamais au directeur (2026-10-20).
                "chain": [(DAYS_TO_ESCALATE, manager - owner)]
                + ([(DAYS_TO_ESCALATE, director - owner)] if self.his_purchase_type == "investment" else []),
            }
        return None

    def _his_alert_urgent(self):
        """Besoin dans moins de 5 jours et rien de commande : alerte, quel que soit l'etat."""
        today = fields.Date.context_today(self)
        for request in self:
            if request.his_urgent_alert_sent or not request.date_required:
                continue
            if request.date_required - today > timedelta(days=URGENT_DAYS):
                continue
            manager, _director = self._his_company_people(request.company_id)
            users = (request.user_id or request.company_id.his_purchase_officer_id) | manager
            if users:
                request._his_notify(users, lambda r: r._his_text_urgent())
                request._his_schedule(users, lambda r: r._his_text_urgent_label(), today)
            request.his_urgent_alert_sent = True

    @api.model
    def _cron_his_followup(self):
        self.search([("state", "in", ("sourcing", "ordered"))])._his_update_progress()
        if fields.Date.context_today(self).weekday() in WEEKEND:
            # Ni rappel ni escalade vendredi et samedi (recette P-06) : dimanche rattrape.
            return
        requests = self.search([("state", "in", list(OPEN_STATES))])
        requests._his_run_followup()
        requests._his_alert_urgent()
        self.env["purchase.order"]._cron_his_followup()
        self.env["purchase.requisition"]._cron_his_followup()

    @api.model
    def _cron_his_weekly_digest(self):
        """Lundi : toutes les demandes ouvertes, la plus ancienne d'abord."""
        for company in self.env["res.company"].search([]):
            manager, director = self._his_company_people(company)
            recipients = (manager | director).partner_id.filtered("email")
            if not recipients:
                continue
            requests = self.search(
                [("company_id", "=", company.id), ("state", "in", list(OPEN_STATES))], order="create_date asc"
            )
            body = self.env["ir.qweb"]._render(
                "his_purchase.weekly_digest_body",
                {"requests": requests, "company": company, "today": fields.Date.context_today(self)},
            )
            self.env["mail.mail"].sudo().create(
                {
                    "subject": _("Open purchase requests: %s", len(requests)),
                    "body_html": body,
                    "email_from": company.email_formatted or self.env.user.email_formatted,
                    "recipient_ids": [(6, 0, recipients.ids)],
                    "auto_delete": True,
                }
            )


class HisPurchaseRequestLine(models.Model):
    _name = "his.purchase.request.line"
    _description = "Purchase Request Line"
    _order = "request_id, sequence, id"

    sequence = fields.Integer(default=10)
    request_id = fields.Many2one("his.purchase.request", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="request_id.company_id", store=True)
    state = fields.Selection(related="request_id.state")
    product_id = fields.Many2one(
        "product.product", string="Product", domain=[("purchase_ok", "=", True)], check_company=True
    )
    description = fields.Char(string="Description")
    product_qty = fields.Float(string="Quantity", digits="Product Unit", default=1.0, required=True)
    product_uom_id = fields.Many2one(
        "uom.uom",
        string="Unit",
        compute="_compute_product_uom_id",
        store=True,
        readonly=False,
        required=True,
        precompute=True,
    )
    currency_id = fields.Many2one(related="request_id.currency_id")
    estimated_price_unit = fields.Monetary(string="Estimated Unit Price (excl. tax)")
    estimated_subtotal = fields.Monetary(
        string="Estimated Subtotal", compute="_compute_estimated_subtotal", store=True, precompute=True
    )
    estimated_tax = fields.Monetary(string="Estimated Taxes", compute="_compute_estimated_tax", store=True)
    purchase_line_ids = fields.One2many("purchase.order.line", "his_request_line_id", string="Order Lines")
    qty_ordered = fields.Float(
        string="Ordered", compute="_compute_qty_ordered", compute_sudo=True, digits="Product Unit"
    )
    qty_in_progress = fields.Float(
        string="Quantity Being Sourced", compute="_compute_qty_ordered", compute_sudo=True, digits="Product Unit"
    )
    his_monthly_requisition_id = fields.Many2one(
        "purchase.requisition",
        string="Next Monthly Order",
        readonly=True,
        copy=False,
        help="Waiting to be added to the next monthly order of this blanket order.",
    )

    _check_qty = models.Constraint("CHECK(product_qty > 0)", "The quantity must be greater than zero.")

    @api.depends("product_id")
    def _compute_product_uom_id(self):
        for line in self:
            if line.product_id:
                line.product_uom_id = line.product_id.uom_id
            elif not line.product_uom_id:
                line.product_uom_id = self.env.ref("uom.product_uom_unit")

    @api.depends("product_qty", "estimated_price_unit")
    def _compute_estimated_subtotal(self):
        for line in self:
            line.estimated_subtotal = line.product_qty * line.estimated_price_unit

    @api.depends("product_id", "product_qty", "estimated_price_unit", "company_id")
    def _compute_estimated_tax(self):
        for line in self:
            taxes = line.product_id.supplier_taxes_id.filtered(
                lambda t, company=line.company_id: t.company_id == company
            )
            if not taxes:
                line.estimated_tax = 0.0
                continue
            res = taxes.compute_all(line.estimated_price_unit, line.currency_id, line.product_qty, line.product_id)
            line.estimated_tax = res["total_included"] - res["total_excluded"]

    @api.depends(
        "product_uom_id", "purchase_line_ids.product_qty", "purchase_line_ids.product_uom_id", "purchase_line_ids.state"
    )
    def _compute_qty_ordered(self):
        for line in self:
            confirmed = line.purchase_line_ids.filtered(lambda p: p.state in ("to approve", "purchase"))
            drafts = line.purchase_line_ids.filtered(lambda p: p.state in ("draft", "sent"))
            line.qty_ordered = sum(
                p._his_qty_in_request_uom() for p in confirmed.filtered(lambda p: p.state == "purchase")
            )
            # Ce qui reste a sourcer : les demandes de prix concurrentes visent le
            # meme besoin, elles comptent une fois (la plus grosse), pas en somme.
            line.qty_in_progress = sum(p._his_qty_in_request_uom() for p in confirmed) + max(
                [p._his_qty_in_request_uom() for p in drafts] or [0.0]
            )

    @api.constrains("product_id", "description", "product_qty")
    def _check_product_or_description(self):
        for line in self:
            if not line.product_id and not line.description:
                raise ValidationError(_("Each line needs a product or a description."))

    @api.constrains("estimated_price_unit")
    def _check_estimate(self):
        if any(line.estimated_price_unit < 0 for line in self):
            raise ValidationError(_("The estimated price cannot be negative."))

    def _his_check_editable(self, vals=None):
        if self.env["his.purchase.request"]._his_is_purchasing():
            return
        if vals is not None and self._his_catalogue_may_write(vals):
            return
        if any(line.request_id.state != "draft" for line in self):
            raise UserError(_("A submitted request can only be changed by the purchasing team."))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._his_check_editable()
        return lines

    def _his_catalogue_may_write(self, vals):
        """Le responsable catalogue pose l'article d'une ligne qui n'en a pas,
        sur une demande approuvee ; il ne touche ni quantite ni prix."""
        return (
            set(vals) <= CATALOGUE_FIELDS
            and self.env.user.has_group("his_purchase.group_catalogue")
            and all(not line.product_id and line.request_id.state == "approved" for line in self)
        )

    def write(self, vals):
        self._his_check_editable(vals)
        res = super().write(vals)
        if "request_id" in vals:
            self._his_check_editable()  # la demande d'arrivee aussi doit etre un brouillon
        if "product_id" in vals:
            self.request_id._his_close_catalogue()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_if_editable(self):
        self._his_check_editable()

    def _his_remaining_qty(self):
        self.ensure_one()
        return max(self.product_qty - self.qty_in_progress, 0.0)
