# Part of Odoo. See LICENSE file for full copyright and licensing details.
import logging
import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

ROOT = "All / Retail & Consommables (Storable)"

# XML ID -> complete_name de la categorie DEJA PRESENTE en base.
# Le module ne cree aucune categorie : il se rattache a l'arborescence existante
# (cf. MDM section 4.1). Une entree non resolue est simplement ignoree, avec un
# avertissement au log.
MDM_CATEGORIES = {
    "categ_retail": ROOT,
    "categ_book": f"{ROOT} / Book",
    "categ_cafe": f"{ROOT} / Café",
    "categ_cafe_biscuits": f"{ROOT} / Café / Biscuits & Gâteaux",
    "categ_cafe_boissons": f"{ROOT} / Café / Boissons",
    "categ_cafe_bonbons": f"{ROOT} / Café / Bonbons",
    "categ_cafe_chocolat": f"{ROOT} / Café / Chocolat",
    "categ_cafe_divers": f"{ROOT} / Café / Divers",
    "categ_cafe_snacks": f"{ROOT} / Café / Snacks",
    "categ_copy": f"{ROOT} / Copy",
    "categ_copy_bureautique": f"{ROOT} / Copy / Articles Bureautique",
    "categ_copy_flexy": f"{ROOT} / Copy / Flexy",
    "categ_copy_impression": f"{ROOT} / Copy / Impression",
    "categ_copy_photocopie": f"{ROOT} / Copy / Photocopie",
    "categ_copy_scan": f"{ROOT} / Copy / Scan",
    "categ_menage": f"{ROOT} / Ménage & Nettoyage",
    "categ_restaurant": f"{ROOT} / Restaurant",
    "categ_resto_alimentations": f"{ROOT} / Restaurant / Alimentations",
    "categ_resto_epices": f"{ROOT} / Restaurant / Épices",
    "categ_resto_fruits": f"{ROOT} / Restaurant / Fruits",
    "categ_resto_legumes": f"{ROOT} / Restaurant / Légumes",
    "categ_resto_viandes": f"{ROOT} / Restaurant / Viandes",
}


# Famille -> 4 chiffres : BEV-0001. Prefixes jamais attribues : l'ancienne
# convention (CAF...), l'ancien compteur opaque (INV) et les etiquettes de biens (PAT).
ARTICLE_CODE = re.compile(r"^([A-Z]{3})-(\d{4,})$")
RESERVED_PREFIXES = ("CAF", "COP", "RES", "NET", "SAN", "INV", "PAT")


class ProductCategory(models.Model):
    _inherit = "product.category"

    his_code_prefix = fields.Char(
        string="Article Code Prefix",
        size=3,
        help="Three capital letters naming the article family, e.g. BEV. New products of this "
        "category and of its subcategories are numbered BEV-0001, BEV-0002... Changing it never "
        "renumbers existing products.",
    )

    default_tracking = fields.Selection(
        selection=[
            ("serial", "By Serial Number"),
            ("lot", "By Lots"),
            ("none", "By Quantity"),
        ],
        string="Default Tracking",
        help="Applied automatically to storable products created in this category. A "
        "value entered manually on the product is kept.",
    )
    default_use_expiration_date = fields.Boolean(
        string="Default Expiration Date",
        help="Enables expiration date tracking on products created in this category.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        categories = super().create(vals_list)
        for prefix in set(categories.mapped("his_code_prefix")) - {False}:
            self._his_code_sequence(prefix)
        return categories

    def write(self, vals):
        res = super().write(vals)
        if vals.get("his_code_prefix"):
            self._his_code_sequence(vals["his_code_prefix"])
        return res

    @api.constrains("his_code_prefix")
    def _check_his_code_prefix(self):
        for categ in self:
            prefix = categ.his_code_prefix
            if prefix and (not re.fullmatch(r"[A-Z]{3}", prefix) or prefix in RESERVED_PREFIXES):
                raise ValidationError(
                    _(
                        'The article code prefix "%(prefix)s" must be three capital letters, and none of the '
                        "reserved ones (%(reserved)s).",
                        prefix=prefix,
                        reserved=", ".join(RESERVED_PREFIXES),
                    )
                )

    def _his_article_family(self):
        """Prefixe de la categorie, sinon celui de son plus proche ancetre."""
        categ = self.sudo()
        while categ and not categ.his_code_prefix:
            categ = categ.parent_id
        return categ.his_code_prefix or False

    @api.model
    def _his_code_sequence(self, prefix):
        """Le compteur de la famille, commun aux trois societes.

        Cree avec le prefixe (create/write ci-dessous) ou a l'installation (SRV, MNU), donc avant
        le premier article : deux articles simultanes ne peuvent pas creer deux compteurs.
        """
        Sequence = self.env["ir.sequence"].sudo()
        code = f"his.article.{prefix}"
        return Sequence.search([("code", "=", code), ("company_id", "=", False)], limit=1) or Sequence.create(
            {"name": f"Article {prefix}", "code": code, "prefix": f"{prefix}-", "padding": 4, "company_id": False}
        )

    @api.model
    def _bind_mdm_xmlids(self):
        """Rattache les categories existantes aux XML IDs du MDM.

        Appele par data/mdm_bind_data.xml AVANT tout autre fichier de donnees.
        Sans cela, les fichiers suivants creeraient une arborescence en double
        a cote de celle deja en production.
        """
        categories = self.search([("complete_name", "in", list(MDM_CATEGORIES.values()))])
        by_path = {c.complete_name: c for c in categories}

        data_list = [
            {"xml_id": f"his_stock_mdm.{xml_id}", "record": by_path[path], "noupdate": False}
            for xml_id, path in MDM_CATEGORIES.items()
            if path in by_path
        ]
        self.env["ir.model.data"]._update_xmlids(data_list)

        missing = [p for p in MDM_CATEGORIES.values() if p not in by_path]
        if missing:
            _logger.warning(
                "MDM: %d categorie(s) introuvable(s) en base, a creer manuellement "
                "puis relancer la mise a jour du module: %s",
                len(missing),
                ", ".join(missing),
            )
