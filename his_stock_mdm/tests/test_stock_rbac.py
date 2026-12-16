# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Separation des taches Collaborateur/Manager sur les ajustements de stock,
et cycle de vie de l'inventaire physique annuel.

Comme dans his_crm_pipeline/tests/test_roles.py : tout est joue en
`with_user()`, jamais en superutilisateur, sinon le test ne prouve rien sur ce
qu'un role peut ou ne peut pas faire."""

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestStockRbac(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.boissons = cls.env.ref("his_stock_mdm.categ_cafe_boissons")
        cls.stock_location = cls.env.ref("stock.stock_location_stock")
        cls.collaborateur = cls._user("collaborateur-test", "stock.group_stock_user")
        cls.manager = cls._user("manager-test", "stock.group_stock_manager")
        cls.counter = 0

    @classmethod
    def _user(cls, login, group_xmlid):
        return cls.env["res.users"].create(
            {
                "name": login,
                "login": login,
                "group_ids": [
                    (
                        6,
                        0,
                        [
                            cls.env.ref("base.group_user").id,
                            cls.env.ref(group_xmlid).id,
                        ],
                    )
                ],
            }
        )

    def _product(self, **vals):
        type(self).counter += 1
        return self.env["product.template"].create(
            {
                "name": "Test RBAC %d" % self.counter,
                "categ_id": self.boissons.id,
                "type": "consu",
                "is_storable": True,
                "list_price": 100.0,
                **vals,
            }
        )

    def _scrap(self):
        product = self._product()
        return self.env["stock.scrap"].create(
            {
                "product_id": product.product_variant_id.id,
                "location_id": self.stock_location.id,
                "scrap_qty": 1.0,
                "scrap_reason_tag_ids": [(6, 0, self.env.ref("his_stock_mdm.scrap_reason_autre").ids)],
                "scrap_note": "Test RBAC",
            }
        )

    def _quant_a_appliquer(self):
        product = self._product()
        return (
            self.env["stock.quant"]
            .with_context(inventory_mode=True)
            .create(
                {
                    "product_id": product.product_variant_id.id,
                    "location_id": self.stock_location.id,
                    "inventory_quantity": 10,
                }
            )
        )

    # --- Pertes : Collaborateur propose, Manager valide ----------------------

    def test_le_responsable_stock_cree_un_article(self):
        # Recette P-17 : en Odoo 19, creer un article demande « Produits / Creer »,
        # qu'aucun role ne donnait ; le catalogue est au responsable stock (MDM).
        produit = (
            self.env["product.template"]
            .with_user(self.manager)
            .create({"name": "Article recette P-17", "categ_id": self.boissons.id, "type": "consu"})
        )
        self.assertTrue(produit)
        with self.assertRaises(AccessError):
            self.env["product.template"].with_user(self.collaborateur).create({"name": "Refuse"})

    def test_collaborateur_can_create_scrap_but_not_validate(self):
        scrap = self._scrap()
        scrap.with_user(self.collaborateur).scrap_note = "Ajusté par le collaborateur"
        with self.assertRaises(AccessError):
            scrap.with_user(self.collaborateur).do_scrap()

    def test_manager_can_validate_scrap(self):
        scrap = self._scrap()
        scrap.with_user(self.manager).do_scrap()
        self.assertEqual(scrap.state, "done")

    # --- Comptages : Collaborateur compte, Manager applique ------------------

    def test_collaborateur_can_count_but_not_apply(self):
        quant = self._quant_a_appliquer()
        self.assertTrue(quant.inventory_quantity_set)
        with self.assertRaises(AccessError):
            quant.with_user(self.collaborateur).action_apply_inventory()

    def test_manager_can_apply_inventory(self):
        quant = self._quant_a_appliquer()
        quant.with_user(self.manager).action_apply_inventory()
        self.assertFalse(quant.inventory_quantity_set)

    # --- Inventaire annuel : ouverture, cloture, verrou ----------------------

    def test_annual_inventory_open_and_close_by_manager(self):
        inventaire = self.env["his.inventaire.annuel"].with_user(self.manager).create({"name": "Test 2026"})
        inventaire.with_user(self.manager).action_cloturer()
        self.assertEqual(inventaire.state, "cloture")
        self.assertEqual(inventaire.cloture_par_id, self.manager)

    def test_annual_inventory_close_blocked_for_collaborateur(self):
        inventaire = self.env["his.inventaire.annuel"].create({"name": "Test 2027"})
        with self.assertRaises(AccessError):
            inventaire.with_user(self.collaborateur).action_cloturer()

    def test_annual_inventory_close_blocked_by_pending_count(self):
        self._quant_a_appliquer()  # comptage saisi, jamais applique
        inventaire = self.env["his.inventaire.annuel"].create({"name": "Test 2028"})
        with self.assertRaises(ValidationError):
            inventaire.with_user(self.manager).action_cloturer()

    def test_annual_inventory_constraint_fires_on_direct_write(self):
        """Le verrou de reconciliation vit dans @api.constrains, pas seulement
        dans action_cloturer() : une ecriture directe doit aussi echouer."""
        self._quant_a_appliquer()
        inventaire = self.env["his.inventaire.annuel"].create({"name": "Test 2029"})
        with self.assertRaises(ValidationError):
            inventaire.write({"state": "cloture"})

    def test_annual_inventory_locked_after_closure(self):
        """Cloture verrouillee meme pour le Manager qui l'a prononcee : ce
        n'est pas un document de travail. with_user() est indispensable ici
        (cf. docstring du module) : self.env tourne en superutilisateur et
        contournerait le verrou en silence."""
        inventaire = self.env["his.inventaire.annuel"].create({"name": "Test 2030"})
        inventaire.with_user(self.manager).action_cloturer()
        with self.assertRaises(AccessError):
            inventaire.with_user(self.manager).write({"note": "Tentative de modification"})
        with self.assertRaises(AccessError):
            inventaire.with_user(self.manager).unlink()

    def test_collaborateur_ne_vide_pas_un_stock(self):
        quant = self._quant_a_appliquer()
        quant.with_user(self.manager).action_apply_inventory()
        self.assertEqual(quant.quantity, 10)
        with self.assertRaises(AccessError):
            quant.with_user(self.collaborateur).with_context(
                inventory_mode=True, inventory_report_mode=True
            ).action_set_inventory_quantity_zero()
        perte = self.env["stock.location"].search(
            [("usage", "=", "inventory"), ("company_id", "in", (False, self.env.company.id))], limit=1
        )

        def sortie(user, destination):
            picking = (
                self.env["stock.picking"]
                .with_user(user)
                .create(
                    {
                        "picking_type_id": self.env.ref("stock.picking_type_internal").id,
                        "location_id": quant.location_id.id,
                        "location_dest_id": destination.id,
                        "move_ids": [
                            (
                                0,
                                0,
                                {
                                    "product_id": quant.product_id.id,
                                    "product_uom_qty": 1,
                                    "location_id": quant.location_id.id,
                                    "location_dest_id": destination.id,
                                },
                            )
                        ],
                    }
                )
            )
            picking.action_confirm()
            picking.move_ids.quantity = 1
            picking.move_ids.picked = True
            picking.button_validate()
            return picking

        with self.assertRaisesRegex(AccessError, "loss location"), self.cr.savepoint():
            sortie(self.collaborateur, perte)
        self.assertEqual(quant.quantity, 10)
        sortie(self.manager, perte)
        ailleurs = self.env["stock.location"].create({"name": "Reserve", "location_id": self.stock_location.id})
        self.assertEqual(sortie(self.collaborateur, ailleurs).state, "done")

    def test_collaborateur_n_ecrit_pas_le_stock_directement(self):
        produit = self._product().product_variant_id
        self.env["stock.quant"]._update_available_quantity(produit, self.stock_location, 10)
        quant = self.env["stock.quant"].search(
            [("product_id", "=", produit.id), ("location_id.usage", "=", "internal")]
        )
        Quant = self.env["stock.quant"].with_user(self.collaborateur)
        reserve = self.env["stock.location"].create({"name": "Reserve 2", "location_id": self.stock_location.id})
        cle = {"product_id": produit.id, "location_id": quant.location_id.id}
        with self.assertRaisesRegex(AccessError, "apply a count"), self.cr.savepoint():
            Quant.with_context(inventory_mode=True).create({**cle, "inventory_quantity_auto_apply": 3})
        with self.assertRaisesRegex(AccessError, "apply a count"), self.cr.savepoint():
            quant.with_user(self.collaborateur).write({"quantity": 0})
        with self.assertRaisesRegex(AccessError, "apply a count"), self.cr.savepoint():
            Quant.create({**cle, "location_id": reserve.id, "quantity": 50})
        self.env["ir.default"].with_user(self.collaborateur).set("stock.quant", "quantity", 70, user_id=True)
        for valeurs in ({}, {"inventory_quantity": 1}):
            ligne = Quant.create({**cle, "location_id": reserve.id, **valeurs})
            self.assertEqual(ligne.quantity, 0)
        compte = Quant.with_context(inventory_mode=True).create(
            {**cle, "inventory_quantity": 8}
        )  # compter reste permis
        self.assertEqual((compte.quantity, compte.inventory_quantity), (10, 8))

    def test_la_ligne_d_un_transfert_ne_part_pas_en_perte(self):
        produit = self._product().product_variant_id
        self.env["stock.quant"]._update_available_quantity(produit, self.stock_location, 10)
        source = self.env["stock.quant"].search([("product_id", "=", produit.id)]).location_id
        perte = self.env["stock.location"].search(
            [("usage", "=", "inventory"), ("company_id", "in", (False, self.env.company.id))], limit=1
        )
        reserve = self.env["stock.location"].create({"name": "Reserve 3", "location_id": self.stock_location.id})

        def transfert():
            trajet = {"location_id": source.id, "location_dest_id": reserve.id}
            picking = (
                self.env["stock.picking"]
                .with_user(self.collaborateur)
                .create(
                    {
                        "picking_type_id": self.env.ref("stock.picking_type_internal").id,
                        "move_ids": [(0, 0, {"product_id": produit.id, "product_uom_qty": 2, **trajet})],
                        **trajet,
                    }
                )
            )
            picking.action_confirm()
            picking.move_ids.quantity = 2
            picking.move_ids.picked = True
            return picking

        ouvert = transfert()
        with self.assertRaisesRegex(AccessError, "loss location"), self.cr.savepoint():
            ouvert.move_line_ids.location_dest_id = perte
            ouvert.button_validate()
        fait = transfert()
        fait.button_validate()
        with self.assertRaisesRegex(AccessError, "loss location"), self.cr.savepoint():
            fait.move_line_ids.location_dest_id = perte
        with self.assertRaisesRegex(AccessError, "loss location"), self.cr.savepoint():
            self.env["stock.move.line"].with_user(self.collaborateur).create(
                {
                    "move_id": fait.move_ids.id,
                    "product_id": produit.id,
                    "product_uom_id": produit.uom_id.id,
                    "quantity": 5,
                    "location_id": source.id,
                    "location_dest_id": perte.id,
                }
            )
        fait.move_line_ids.quantity = 1  # corriger une quantite reste permis
        self.assertEqual(fait.move_line_ids.quantity, 1)

    def test_recocher_le_suivi_de_stock_reste_possible(self):
        modele = self._product()
        produit = modele.product_variant_id
        fournisseurs = self.env.ref("stock.stock_location_suppliers")
        move = self.env["stock.move"].create(
            {
                "product_id": produit.id,
                "product_uom_qty": 4,
                "location_id": fournisseurs.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        move._action_confirm()
        move.quantity = 4
        move.picked = True
        move._action_done()
        modele.is_storable = False
        self.env["stock.quant"].search([("product_id", "=", produit.id)]).sudo().unlink()
        gerant = new_test_user(self.env, login="zz_cat", groups="base.group_user,product.group_product_manager")
        modele.with_user(gerant).is_storable = True
        self.assertTrue(modele.is_storable)
