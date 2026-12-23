# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, api, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain
from odoo.tools import float_is_zero


class ProductTemplate(models.Model):
    _inherit = "product.template"

    # --- Hooks create/write --------------------------------------------------
    #
    # Volontairement PAS des @api.constrains / computes :
    #  - default_code est un champ calcule stocke, miroir de la variante,
    #    alimente par l'inverse _set_default_code. Pendant create(),
    #    _validate_fields s'execute avant que l'inverse ait propage la valeur :
    #    une contrainte se declencherait systematiquement a tort.
    #  - tracking est precompute et son calcul intervient avant que is_storable
    #    soit resolu, un compute surcharge lirait donc is_storable=False.
    # Apres create()/write(), les deux valeurs sont fiables.

    @api.model_create_multi
    def create(self, vals_list):
        self.env["product.product"]._his_refuse_typed_code(vals_list)
        templates = super(ProductTemplate, self.with_context(his_codes_by_template=True)).create(vals_list)
        templates = self.browse(templates.ids)
        for template, vals in zip(templates, vals_list, strict=False):
            template._apply_mdm_category_defaults(vals)
        # Apres super() : la categorie par defaut est resolue. Aucune variante encore quand la
        # fiche nait de product.product.create(), qui attribue alors le code lui-meme.
        templates.product_variant_ids._his_assign_code()
        templates._assert_mdm_default_code()
        return templates

    def write(self, vals):
        res = super().write(vals)
        if "default_code" in vals or "active" in vals:
            self._assert_mdm_default_code()
        # MDM regle 3 bis (cf. plus bas). Pas de boucle : l'ecriture de
        # sale_ok ne porte ni list_price ni available_in_pos.
        if ("list_price" in vals or "available_in_pos" in vals) and "sale_ok" not in vals:
            self._mdm_a_mettre_en_vente().write({"sale_ok": True})
        return res

    def _his_article_family(self):
        """Famille du code : la categorie ; a defaut SRV pour un service, MNU pour un menu.

        his_article_family (contexte) : plats livres par un module sans categorie.
        """
        self.ensure_one()
        return (
            self.categ_id._his_article_family()
            or self.env.context.get("his_article_family")
            or {"service": "SRV", "combo": "MNU"}.get(self.type, False)
        )

    # --- MDM Phase 5 : tracabilite heritee de la categorie -------------------

    def _apply_mdm_category_defaults(self, vals):
        """Applique le parametrage de la categorie A LA CREATION uniquement.

        Le MDM prevoit une valeur par defaut heritee pour tout nouveau produit,
        pas une valeur imposee en permanence : une saisie manuelle ulterieure
        doit rester possible. Un changement de categorie ne reajuste donc pas
        la tracabilite.
        """
        self.ensure_one()
        categ = self.categ_id
        if "tracking" not in vals and self.is_storable and categ.default_tracking:
            self.tracking = categ.default_tracking
        if "use_expiration_date" not in vals and self.tracking != "none":
            self.use_expiration_date = categ.default_use_expiration_date

    # --- MDM regle 1 : reference interne obligatoire -------------------------
    # L'unicite est verifiee sur product.product (cf. product_product.py) ;
    # seule la presence est verifiee ici, le template etant le point de saisie.

    def _assert_mdm_default_code(self):
        for template in self:
            if not template.active:
                continue
            # ponytail: sur un template multi-variantes, default_code vaut
            # toujours False (miroir de la variante unique) et les variantes
            # generees par attribut naissent sans reference. L'exiger bloquerait
            # le mecanisme de variantes que le MDM recommande lui-meme (4.4).
            # Regle donc appliquee aux fiches mono-variante = tout le catalogue
            # actuel. A durcir via un assistant de numerotation si besoin.
            if len(template.product_variant_ids) != 1:
                continue
            # Sans famille, il n'y a pas de code a exiger : articles livres par Odoo (pourboire...).
            if not template.default_code and template._his_article_family():
                raise ValidationError(_('The internal reference is required for "%s".', template.name))

    # --- MDM regle 2 : categorie feuille obligatoire -------------------------

    @api.constrains("categ_id")
    def _check_mdm_leaf_category(self):
        for template in self:
            if template.categ_id.child_id:
                raise ValidationError(
                    _(
                        'The category "%(categ)s" is an intermediate node. A product must belong '
                        "to a leaf category (one without subcategories).\nAvailable "
                        "subcategories: %(children)s.",
                        categ=template.categ_id.complete_name,
                        children=", ".join(template.categ_id.child_id.mapped("name")),
                    )
                )

    # --- MDM regle 3 : prix de vente obligatoire si stockable et vendable ----

    @api.constrains("list_price", "type", "is_storable", "sale_ok")
    def _check_mdm_sale_price(self):
        precision = self.env["decimal.precision"].precision_get("Product Price")
        for template in self:
            if (
                template.type == "consu"
                and template.is_storable
                and template.sale_ok
                and float_is_zero(template.list_price, precision_digits=precision)
            ):
                raise ValidationError(
                    _(
                        'A sales price is required for "%s": it is a storable product marked as sellable.',
                        template.name,
                    )
                )

    # --- MDM regle 3 bis — mise en vente automatique au prix saisi -----------
    #
    # Le piege : l'import du catalogue (tools/import_seed_catalogue.py) cree
    # chaque stockable en sale_ok=False et list_price=0, seule facon de
    # respecter la regle 3 sans inventer de prix. Or le POS ne charge que les
    # articles available_in_pos ET sale_ok (_load_pos_data_domain) : un prix
    # saisi ensuite dans l'interface ne rendait jamais l'article visible en
    # caisse (INV-001670 « Caps Cafe Capsules », audit du 2026-09-13).
    #
    # Un article de caisse qui recoit un prix non nul est donc mis en vente.
    # La regle 3 reste entiere : on ne coche jamais sale_ok sur un prix nul et
    # on ne le decoche jamais -- ramener a 0 le prix d'un article vendable leve
    # toujours son erreur, une caisse ne vend donc jamais a 0 DA.
    #  - Hors caisse (ingredients, entretien, emballages : consommes, pas
    #    vendus), rien ne bouge.
    #  - Un sale_ok saisi dans la meme ecriture l'emporte.
    #  - create() n'est pas concerne : l'import y passe sale_ok=False expres.

    def _mdm_a_mettre_en_vente(self):
        precision = self.env["decimal.precision"].precision_get("Product Price")
        return self.filtered(
            lambda t: (
                t.available_in_pos and not t.sale_ok and not float_is_zero(t.list_price, precision_digits=precision)
            )
        )

    @api.onchange("list_price")
    def _onchange_mdm_mise_en_vente(self):
        # Meme regle que write(), mais visible avant l'enregistrement : sans
        # elle, l'utilisateur ne comprend pas pourquoi l'article est devenu
        # vendable.
        if self._mdm_a_mettre_en_vente():
            self.sale_ok = True

    # --- MDM regle 3 ter — un code-barres ne met pas un article en vente -----
    #
    # Le piege : pour un code-barres inconnu de la caisse, le coeur
    # (product_screen.js, _getProductByBarcode) charge l'article sur ce seul
    # code, sans available_in_pos, sale_ok ni categories de la caisse. Un article
    # importe (sale_ok=False, prix 0) passait donc a 0 DA, et sa vente sortait du
    # stock.
    #
    # Les deux chargements qui doivent rester libres passent load_archived : les
    # articles d'un ticket passe (data_service.js) et d'une commande de vente
    # (pos_sale).

    @api.model
    def load_product_from_pos(self, config_id, domain, offset=0, limit=0):
        if not self.env.context.get("load_archived"):
            config = self.env["pos.config"].browse(config_id)
            domain = Domain.AND([domain, self._load_pos_data_domain({}, config)])
        return super().load_product_from_pos(config_id, domain, offset, limit)

    @api.model
    def _load_pos_data_fields(self, config_id):
        # Lu par static/src/app/product_scan.js.
        return [*super()._load_pos_data_fields(config_id), "sale_ok"]

    def _reset_inventory(self):
        # Recocher « Suivi de stock » : les quantites viennent des mouvements passes, pas de l'utilisateur.
        return super(ProductTemplate, self.sudo())._reset_inventory()
