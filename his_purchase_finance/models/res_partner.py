# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Dossier fournisseur : 4 statuts de la Finance, lus sur la societe.

Un fournisseur nait « En attente » (orange) : les demandes de prix marchent,
seule la confirmation finale de la commande attend « Valide » (decision 4 du
2026-11-22). Seule la Finance change le statut.
"""

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .common import is_finance

# Pieces exigees pour valider un dossier (procedure 4.1, reponse de la Finance
# du 2026-12-09). Un tuple = l'une OU l'autre piece : le RC ou l'agrement.
REQUIRED = {
    "company": (("rc", "licence"), "nif", "nis", "tax_certificate", "rib", "id_card"),
    "individual": ("nif", "nis", "id_card", "rib", "tax_certificate"),
    # NIS facultatif pour l'auto-entrepreneur ; sa carte (ou celle d'artisan) exigee.
    "auto_entrepreneur": ("nif", "id_card", "rib", "tax_certificate", "ae_card"),
}

SUPPLIER_STATUSES = [
    ("waiting", "Waiting"),
    ("reserve", "On Reserve"),
    ("validated", "Validated"),
    ("refused", "Refused"),
]


class ResPartner(models.Model):
    _inherit = "res.partner"

    his_supplier_status = fields.Selection(
        SUPPLIER_STATUSES,
        string="Supplier File",
        default="waiting",
        tracking=True,
        copy=False,
        help="Set by Finance. Waiting (orange): not checked yet. On Reserve (red): documents missing, "
        "expired or non-compliant. Validated (green): orders can be confirmed. Refused (dark red).",
    )
    his_supplier_status_reason = fields.Text(string="Supplier File Reason", tracking=True, copy=False)
    his_supplier_document_ids = fields.One2many("his.supplier.document", "partner_id", string="Supplier Documents")
    his_supplier_reserve_ids = fields.One2many("his.supplier.reserve", "partner_id", string="Reservations")
    his_supplier_kind = fields.Selection(
        [("company", "Company"), ("individual", "Individual"), ("auto_entrepreneur", "Auto-Entrepreneur")],
        string="Supplier Kind",
        compute="_compute_his_supplier_kind",
        store=True,
        readonly=False,
        tracking=True,
        help="Decides the documents required to validate the supplier file.",
    )
    his_documents_exempt = fields.Boolean(
        string="No Documents Required",
        tracking=True,
        copy=False,
        help="Public body or utility (electricity, water, telephone): set by Finance.",
    )

    @api.depends("is_company")
    def _compute_his_supplier_kind(self):
        for partner in self:
            if partner.is_company:
                partner.his_supplier_kind = "company"
            elif partner.his_supplier_kind != "auto_entrepreneur":
                partner.his_supplier_kind = "individual"

    def _his_missing_documents(self):
        """Libelles des pieces exigees absentes, expirees ou non conformes ; lu sur la societe."""
        self.ensure_one()
        partner = self.commercial_partner_id.sudo()
        if partner.his_documents_exempt:
            return []
        kind = partner.his_supplier_kind or ("company" if partner.is_company else "individual")
        held = set(
            partner.his_supplier_document_ids.filtered(lambda d: d.status in ("valid", "to_refresh")).mapped("doc_type")
        )
        labels = dict(self.env["his.supplier.document"]._fields["doc_type"]._description_selection(self.env))
        missing = []
        for wanted in REQUIRED[kind]:
            choices = wanted if isinstance(wanted, tuple) else (wanted,)
            if not held & set(choices):
                missing.append(_(" or ").join(labels[c] for c in choices))
        return missing

    # La nature decide des pieces exigees : la changer re-verifie un dossier valide.
    @api.constrains("his_supplier_status", "his_documents_exempt", "his_supplier_kind", "is_company")
    def _check_his_required_documents(self):
        Step = self.env["his.purchase.step"]
        for partner in self:
            if partner.his_supplier_status != "validated" or not Step._his_confirming(partner):
                continue
            open_reserves = partner.commercial_partner_id.sudo().his_supplier_reserve_ids.filtered(
                lambda r: r.state == "open"
            )
            if open_reserves:
                raise ValidationError(
                    _(
                        "The supplier file of %(supplier)s cannot be validated: open reservations: %(reserves)s",
                        supplier=partner.name,
                        reserves="; ".join(open_reserves.mapped("description")),
                    )
                )
            missing = partner._his_missing_documents()
            if missing:
                raise ValidationError(
                    _(
                        "The supplier file of %(supplier)s cannot be validated: missing %(documents)s.",
                        supplier=partner.name,
                        documents=", ".join(missing),
                    )
                )

    @api.constrains("vat", "parent_id", "is_company")
    def _check_his_unique_nif(self):
        Step = self.env["his.purchase.step"]
        for partner in self:
            if not partner.vat or partner.parent_id or not Step._his_confirming(partner):
                continue
            nif = partner.vat.replace(" ", "")
            # Le NIF tel quel ou sans espaces : une recherche indexee, pas tous les tiers.
            others = self.sudo().search(
                [
                    ("id", "!=", partner.id),
                    ("parent_id", "=", False),
                    ("vat", "in", list({partner.vat, nif})),
                    ("company_id", "in", [partner.company_id.id, False]),
                ],
                limit=1,
            )
            if others:
                raise ValidationError(
                    _("The NIF %(nif)s is already used by %(other)s.", nif=partner.vat, other=others[0].name)
                )

    @api.constrains("his_supplier_status", "his_supplier_status_reason")
    def _check_his_supplier_reason(self):
        for partner in self:
            if (
                partner.his_supplier_status in ("reserve", "refused")
                and not (partner.his_supplier_status_reason or "").strip()
            ):
                raise ValidationError(
                    _("Give the reason why the supplier file of %s is on reserve or refused.", partner.name)
                )

    @api.model_create_multi
    def create(self, vals_list):
        if not is_finance(self.env) and any(
            vals.get("his_supplier_status", "waiting") != "waiting" for vals in vals_list
        ):
            raise AccessError(_("Only Finance can validate a supplier file."))
        if not is_finance(self.env) and any(vals.get("his_documents_exempt") for vals in vals_list):
            raise AccessError(_("Only Finance can exempt a supplier from documents."))
        Step = self.env["his.purchase.step"]
        if Step._his_active() and any(vals.get("his_supplier_status") == "validated" for vals in vals_list):
            # separation des taches : qui cree le fournisseur ne valide pas son dossier
            Step._his_raise("supplier_created", fields.Datetime.now(), "supplier_validated")
        partners = super().create(vals_list)
        # Sur le resultat aussi : un default_his_supplier_status du contexte ne passe pas par les valeurs.
        if not is_finance(self.env) and any(
            p.his_supplier_status != "waiting" or p.his_documents_exempt for p in partners
        ):
            raise AccessError(_("Only Finance can validate a supplier file."))
        if Step._his_active(*partners) and any(p.his_supplier_status == "validated" for p in partners):
            Step._his_raise("supplier_created", fields.Datetime.now(), "supplier_validated")
        for partner in partners.filtered(lambda p: p.supplier_rank > 0):
            Step._his_log("supplier_created", partner)
        return partners

    def write(self, vals):
        if (
            "his_supplier_status" in vals
            and not is_finance(self.env)
            and any(partner.his_supplier_status != vals["his_supplier_status"] for partner in self)
        ):
            raise AccessError(_("Only Finance can change the status of a supplier file."))
        if (
            "his_documents_exempt" in vals
            and not is_finance(self.env)
            and any(partner.his_documents_exempt != vals["his_documents_exempt"] for partner in self)
        ):
            raise AccessError(_("Only Finance can exempt a supplier from documents."))
        Step = self.env["his.purchase.step"]
        validated = self.browse()
        if vals.get("his_supplier_status") == "validated" and Step._his_active(self):
            validated = self.filtered(lambda p: p.his_supplier_status != "validated")
            for partner in validated:
                if partner.create_uid == self.env.user:
                    Step._his_raise("supplier_created", partner.create_date, "supplier_validated")
        res = super().write(vals)
        for partner in validated:
            Step._his_log("supplier_validated", partner)
        return res

    def _his_is_supplier(self):
        """Un fournisseur se reconnait a ses pieces, pas au seul compteur supplier_rank, que chacun peut ecrire."""
        partner = self.commercial_partner_id.sudo()
        if not partner:
            return False
        return (
            partner.supplier_rank > 0
            or partner.his_supplier_status != "waiting"
            or bool(self.env["purchase.order"].sudo().search_count([("partner_id", "child_of", partner.id)], limit=1))
            or bool(
                self.env["account.move"]
                .sudo()
                .search_count(
                    [
                        ("commercial_partner_id", "=", partner.id),
                        ("move_type", "in", ("in_invoice", "in_refund", "in_receipt")),
                    ],
                    limit=1,
                )
            )
        )

    def _his_supplier_blockers(self):
        """Ce qui empeche de confirmer une commande chez ce fournisseur ; vide si rien."""
        self.ensure_one()
        partner = self.commercial_partner_id.sudo()
        blockers = []
        if partner.his_supplier_status != "validated":
            blockers.append(
                _(
                    "the supplier file of %(supplier)s is “%(status)s”",
                    supplier=partner.name,
                    status=dict(self._fields["his_supplier_status"]._description_selection(self.env))[
                        partner.his_supplier_status
                    ],
                )
            )
        missing = partner._his_missing_documents()
        if missing:
            blockers.append(_("documents missing: %s", ", ".join(missing)))
        bad = partner.his_supplier_document_ids.filtered(lambda d: d.status in ("expired", "non_compliant"))
        if bad:
            blockers.append(_("documents expired or non-compliant: %s", ", ".join(bad.mapped("display_name"))))
        return blockers
