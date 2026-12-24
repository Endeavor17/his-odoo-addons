# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Un seul test par regle du MDM. Il echoue si une regle saute."""

from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestGovernance(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.boissons = cls.env.ref("his_stock_mdm.categ_cafe_boissons")
        cls.viandes = cls.env.ref("his_stock_mdm.categ_resto_viandes")
        # Book a gagne une sous-arborescence reelle (16 rayons) : ce n'est plus
        # une categorie terminale, donc plus utilisable comme second exemple de
        # feuille pour ces tests. Articles Bureautique reste une feuille et
        # n'est eligible ni Format ni Variante.
        cls.other_leaf = cls.env.ref("his_stock_mdm.categ_copy_bureautique")
        cls.cafe = cls.env.ref("his_stock_mdm.categ_cafe")  # noeud intermediaire

        cls.counter = 0

    def _product(self, **vals):
        type(self).counter += 1
        return self.env["product.template"].create(
            {
                "name": "Test MDM %d" % self.counter,
                "default_code": "TEST-MDM-%d" % self.counter,
                "categ_id": self.boissons.id,
                "type": "consu",
                "is_storable": True,
                "list_price": 100.0,
                **vals,
            }
        )

    # --- Regle 1 : reference interne obligatoire et unique -------------------

    def test_default_code_required_on_write(self):
        """La reference est auto-attribuee a la creation ; la vider est refuse."""
        product = self._product()
        with self.assertRaises(ValidationError):
            product.default_code = False

    def test_default_code_unique(self):
        self._product(default_code="MDM-UNIQ-1")
        with self.assertRaises(ValidationError):
            self._product(default_code="MDM-UNIQ-1")

    # --- Regle 1 bis : code article = famille + numero (BEV-0001) ------------

    def test_code_follows_the_family_of_the_category(self):
        first = self._product(default_code=False)
        other = self._product(default_code=False, categ_id=self.other_leaf.id)
        second = self._product(default_code=False)
        self.assertRegex(first.default_code, r"^BEV-\d{4}$")
        self.assertRegex(other.default_code, r"^OFF-\d{4}$")
        self.assertEqual(int(second.default_code[4:]), int(first.default_code[4:]) + 1, "chaque famille a son compteur")

    def test_code_of_a_product_created_as_variant(self):
        """product.product.create() cree la fiche apres coup : le code y arrive aussi."""
        variant = self.env["product.product"].create({"name": "Eau", "categ_id": self.boissons.id})
        self.assertRegex(variant.default_code, r"^BEV-\d{4}$")
        self.assertEqual(variant.product_tmpl_id.default_code, variant.default_code)

    def test_subcategory_inherits_the_family(self):
        shelf = self.env["product.category"].create(
            {"name": "Rayon test", "parent_id": self.env.ref("his_stock_mdm.categ_book").id}
        )
        self.assertRegex(self._product(default_code=False, categ_id=shelf.id).default_code, r"^BOK-\d{4}$")

    def test_service_and_menu_without_category(self):
        service = self._product(default_code=False, categ_id=False, type="service", is_storable=False)
        self.assertRegex(service.default_code, r"^SRV-\d{4}$")

    def test_loaded_code_moves_the_counter(self):
        """Un code pose par la reprise n'est jamais redonne, meme a une fiche archivee."""
        loaded = self._product(default_code="BEV-7000")
        self.assertEqual(loaded.default_code, "BEV-7000")
        self.assertEqual(self._product(default_code=False).default_code, "BEV-7001")
        loaded.active = False
        with self.assertRaises(ValidationError):
            self._product(default_code="BEV-7000")

    def test_code_loaded_on_an_existing_product_moves_the_counter(self):
        product = self._product(default_code="LEGACY-1")
        product.default_code = "BEV-7000"
        self.assertEqual(self._product(default_code=False).default_code, "BEV-7001")

    def test_every_variant_gets_its_own_code(self):
        attribute = self.env["product.attribute"].create(
            {"name": "Parfum test", "value_ids": [(0, 0, {"name": "Citron"}), (0, 0, {"name": "Menthe"})]}
        )
        line = {"attribute_id": attribute.id, "value_ids": [(6, 0, attribute.value_ids.ids)]}
        born_with = self._product(default_code=False, attribute_line_ids=[(0, 0, line)])
        added_later = self._product(default_code=False)
        added_later.attribute_line_ids = [(0, 0, line)]
        codes = (born_with | added_later).product_variant_ids.mapped("default_code")
        self.assertEqual(len(set(codes)), 4, codes)
        for code in codes:
            self.assertRegex(code or "", r"^BEV-\d{4}$")

    def test_counter_exists_before_the_first_article(self):
        """Deux premiers articles simultanes ne doivent pas creer deux compteurs."""
        self.env["product.category"].create({"name": "Famille neuve", "his_code_prefix": "ZZZ"})
        for prefix in ("ZZZ", "SRV", "MNU"):
            self.assertEqual(self.env["ir.sequence"].search_count([("code", "=", f"his.article.{prefix}")]), 1, prefix)

    def test_loaded_code_must_match_the_family(self):
        with self.assertRaises(ValidationError):
            self._product(default_code="CHO-7000")

    def test_retired_prefix_rejected(self):
        for bad in ("CAF-BOI-001", "cop-imp-002", "RES - 003", "NET-01", "SAN-9", "INV-000001"):
            with self.assertRaises(ValidationError, msg=bad):
                self._product(default_code=bad)

    def test_prefix_format(self):
        for bad in ("bev", "BE", "B3V", "INV", "PAT"):
            with self.assertRaises(ValidationError, msg=bad):
                self.boissons.his_code_prefix = bad

    def test_user_neither_types_nor_changes_a_code(self):
        user = new_test_user(self.env, login="mdm_magasin", groups="stock.group_stock_manager")
        Template = self.env["product.template"].with_user(user)
        vals = {"name": "Jus", "categ_id": self.boissons.id}
        product = Template.create(vals)
        self.assertRegex(product.default_code, r"^BEV-\d{4}$")
        with self.assertRaises(UserError):
            Template.create({**vals, "default_code": "BEV-9000"})
        with self.assertRaises(UserError):
            product.default_code = "BEV-9000"
        # Une fiche historique sans code : l'utilisateur n'en saisit pas davantage.
        bare = self.env["product.template"].create({"name": "Sans code", "type": "consu"})
        self.assertFalse(bare.default_code)
        with self.assertRaises(UserError):
            bare.with_user(user).default_code = "MON-CODE"
        # Reecrire la meme valeur (import de mise a jour) reste permis.
        product.write({"default_code": product.default_code, "name": "Jus d'orange"})

    def test_user_must_choose_a_family(self):
        user = new_test_user(self.env, login="mdm_magasin", groups="stock.group_stock_manager")
        divers = self.env.ref("his_stock_mdm.categ_cafe_divers")
        for categ in (False, divers.id):
            with self.assertRaises(UserError):
                self.env["product.template"].with_user(user).create({"name": "Sans famille", "categ_id": categ})

    def test_reference_is_permanent(self):
        """Changer categorie/type/attributs ne regenere jamais la reference."""
        product = self._product(default_code=False, categ_id=self.boissons.id)
        reference = product.default_code
        product.write({"categ_id": self.other_leaf.id, "sale_ok": False})
        self.assertEqual(product.default_code, reference)
        product.write({"type": "service", "is_storable": False})
        self.assertEqual(product.default_code, reference)

    def test_legacy_reference_untouched_on_unrelated_write(self):
        """Une fiche historique en CAF- reste modifiable sur les autres champs."""
        product = self._product(default_code="LEGACY-PROBE")
        # SQL brut assume et limite au test : c'est le seul moyen de fabriquer
        # l'etat « fiche historique » que la contrainte interdit precisement de
        # creer par l'ORM. Aucun SQL brut dans le code du module.
        # default_code est stocke sur la variante ET sur le template (miroir
        # calcule stocke) : les deux lignes doivent etre mises a jour.
        # flush_all() d'abord, sinon les valeurs encore en cache seraient
        # reecrites par-dessus l'UPDATE au prochain flush.
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE product_product SET default_code = 'CAF-BOI-001' WHERE id = %s", [product.product_variant_id.id]
        )
        self.env.cr.execute("UPDATE product_template SET default_code = 'CAF-BOI-001' WHERE id = %s", [product.id])
        product.product_variant_id.invalidate_recordset(["default_code"])
        product.invalidate_recordset(["default_code"])
        product.write({"name": "Renommé sans toucher à la référence"})
        self.assertEqual(product.default_code, "CAF-BOI-001")

    # --- Regle 2 : categorie feuille ----------------------------------------

    def test_category_must_be_leaf(self):
        self.assertTrue(self.cafe.child_id, "Café doit rester un noeud intermediaire")
        with self.assertRaises(ValidationError):
            self._product(categ_id=self.cafe.id)

    # --- Regle 3 : prix de vente obligatoire si stockable et vendable -------

    def test_sale_price_required(self):
        with self.assertRaises(ValidationError):
            self._product(list_price=0.0, sale_ok=True)

    def test_sale_price_not_required_if_not_sellable(self):
        self._product(list_price=0.0, sale_ok=False)  # ne doit pas lever

    def test_sale_price_not_required_for_service(self):
        self._product(list_price=0.0, type="service", is_storable=False)

    # --- Regle 3 bis : mise en vente automatique au prix saisi --------------

    def _article_pos_sans_prix(self, **vals):
        """L'etat que laisse l'import du catalogue."""
        return self._product(**{"sale_ok": False, "list_price": 0.0, "available_in_pos": True, **vals})

    def test_prix_saisi_rend_vendable_un_article_pos(self):
        product = self._article_pos_sans_prix()
        product.write({"list_price": 70})
        self.assertTrue(product.sale_ok)

    def test_prix_saisi_hors_pos_ne_rend_pas_vendable(self):
        """Ingredients, entretien, emballages : consommes, jamais vendus."""
        product = self._article_pos_sans_prix(available_in_pos=False)
        product.write({"list_price": 70})
        self.assertFalse(product.sale_ok)

    def test_sale_ok_explicite_respecte(self):
        product = self._article_pos_sans_prix()
        product.write({"list_price": 70, "sale_ok": False})
        self.assertFalse(product.sale_ok)

    def test_mise_en_pos_avec_prix_rend_vendable(self):
        product = self._article_pos_sans_prix(list_price=70.0, available_in_pos=False)
        self.assertFalse(product.sale_ok, "create() ne coche rien")
        product.write({"available_in_pos": True})
        self.assertTrue(product.sale_ok)

    def test_prix_zero_toujours_refuse(self):
        """La regle 3 tient : jamais de vente a 0 DA, jamais de decochage."""
        product = self._product(available_in_pos=True)
        with self.assertRaises(ValidationError):
            product.write({"list_price": 0})

    def test_prix_via_variante(self):
        product = self._article_pos_sans_prix()
        product.product_variant_id.write({"lst_price": 70})
        self.assertTrue(product.sale_ok)

    def test_onchange_prix(self):
        """La case se coche a la saisie, avant l'enregistrement."""
        form = Form(self._article_pos_sans_prix())
        form.list_price = 70
        self.assertTrue(form.sale_ok)

    # --- Regle 6 : eligibilite des attributs par categorie ------------------

    def _add_attribute_line(self, template, attribute, value):
        return self.env["product.template.attribute.line"].create(
            {
                "product_tmpl_id": template.id,
                "attribute_id": attribute.id,
                "value_ids": [(6, 0, value.ids)],
            }
        )

    def test_format_rejected_on_ineligible_category(self):
        template = self._product(categ_id=self.other_leaf.id)
        fmt = self.env.ref("his_stock_mdm.attribute_format")
        with self.assertRaises(ValidationError):
            self._add_attribute_line(template, fmt, self.env.ref("his_stock_mdm.format_33cl"))

    def test_format_accepted_on_eligible_category(self):
        template = self._product(categ_id=self.boissons.id)
        fmt = self.env.ref("his_stock_mdm.attribute_format")
        self._add_attribute_line(template, fmt, self.env.ref("his_stock_mdm.format_33cl"))

    def test_unrestricted_attribute_accepted_anywhere(self):
        """allowed_categ_ids vide = pas de restriction (cas « Marque »)."""
        attribute = self.env["product.attribute"].create({"name": "Marque Test MDM"})
        value = self.env["product.attribute.value"].create({"name": "Ghadir", "attribute_id": attribute.id})
        self._add_attribute_line(self._product(categ_id=self.other_leaf.id), attribute, value)

    # --- Phase 5 : tracabilite retiree --------------------------------------

    def test_no_category_forces_lot_tracking(self):
        """Le MDM Phase 5 imposait lot + peremption sur le frais Restaurant.

        Retire le 2026-09-09 : aucun article alimentaire n'est vendu en caisse,
        la contrainte ne pesait donc qu'a la reception, ou elle exigeait un
        numero de lot sur chaque sac de farine. Ce test garde la porte fermee --
        remettre 'lot' sur une categorie le fait echouer, et c'est le seul
        endroit qui dit pourquoi ce serait un retour en arriere.
        """
        meat = self._product(categ_id=self.viandes.id)
        self.assertEqual(meat.tracking, "none")
        self.assertFalse(meat.use_expiration_date)

        drink = self._product(categ_id=self.boissons.id)
        self.assertEqual(drink.tracking, "none")
        self.assertFalse(drink.use_expiration_date)

        tracees = self.env["product.category"].search([("default_tracking", "=", "lot")])
        self.assertFalse(
            tracees, "ces categories retraceraient le prochain produit cree : %s" % tracees.mapped("complete_name")
        )

    # --- Phase 6 : valorisation par categorie -------------------------------

    def test_costing_method_per_category(self):
        self.assertEqual(self.viandes.property_cost_method, "fifo")
        self.assertEqual(self.boissons.property_cost_method, "average")
        self.assertEqual(self.viandes.property_valuation, "real_time")

    # --- Phase 7 : motif de perte -------------------------------------------

    def _scrap(self, **vals):
        product = self._product(categ_id=self.boissons.id)
        return self.env["stock.scrap"].create(
            {
                "product_id": product.product_variant_id.id,
                "scrap_qty": 1.0,
                **vals,
            }
        )

    def test_scrap_reason_required(self):
        with self.assertRaises(ValidationError):
            self._scrap()

    def test_scrap_autre_requires_note(self):
        autre = self.env.ref("his_stock_mdm.scrap_reason_autre")
        with self.assertRaises(ValidationError):
            self._scrap(scrap_reason_tag_ids=[(6, 0, autre.ids)])
        self._scrap(scrap_reason_tag_ids=[(6, 0, autre.ids)], scrap_note="Inondation")

    # --- Phase 3 / 8 : chaque caisse tire de son propre emplacement ---------

    def test_pos_sources_own_location(self):
        for pos_xmlid, loc_xmlid in [
            ("pos_config_cafeteria", "loc_cafeteria"),
            ("pos_config_restaurant", "loc_cafeteria"),  # boissons : stock unique (2026-10-27)
            ("pos_config_copy_center", "loc_copy_center"),
        ]:
            config = self.env.ref("his_stock_mdm.%s" % pos_xmlid)
            location = self.env.ref("his_stock_mdm.%s" % loc_xmlid)
            self.assertEqual(config.picking_type_id.default_location_src_id, location)
            self.assertEqual(location.location_id, self.env.ref("stock.warehouse0").lot_stock_id)
