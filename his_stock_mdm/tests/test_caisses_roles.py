"""Recette P-18 : n'importe quel utilisateur POS ouvrait n'importe quelle caisse.
Decision de Mohamed (2026-10-17) : un role par caisse, donne par le poste."""

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestCaissesRoles(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.cafeteria = ref("his_stock_mdm.pos_config_cafeteria")
        cls.copy_center = ref("his_stock_mdm.pos_config_copy_center")
        cls.hana = new_test_user(cls.env, login="recette_hana", groups="his_stock_mdm.group_caisse_copy_center")
        cls.chef = new_test_user(cls.env, login="recette_chef_pos", groups="point_of_sale.group_pos_manager")

    def test_chaque_caisse_a_son_role(self):
        self.assertTrue(self.hana.has_group("point_of_sale.group_pos_user"), "le role de caisse donne le POS")
        for xmlid in ("pos_config_cafeteria", "pos_config_restaurant", "pos_config_copy_center"):
            self.assertTrue(self.env.ref(f"his_stock_mdm.{xmlid}").his_group_ids, xmlid)

    def test_la_caissiere_ne_voit_et_n_ouvre_que_sa_caisse(self):
        Config = self.env["pos.config"].with_user(self.hana)
        mes_caisses = Config.search([("his_is_my_till", "=", True)])
        self.assertIn(self.copy_center, mes_caisses)
        self.assertNotIn(self.cafeteria, mes_caisses)
        with self.assertRaises(AccessError):
            self.cafeteria.with_user(self.hana).open_ui()

    def test_le_responsable_pos_voit_tout(self):
        mes_caisses = self.env["pos.config"].with_user(self.chef).search([("his_is_my_till", "=", True)])
        self.assertIn(self.cafeteria, mes_caisses)
        self.assertIn(self.copy_center, mes_caisses)

    def test_le_restaurant_vend_les_boissons_de_son_stock(self):
        """2026-10-27 : le Restaurant vend les boissons, prises sur le stock unique des caisses."""
        restaurant = self.env.ref("his_stock_mdm.pos_config_restaurant")
        self.assertIn(self.env.ref("his_stock_mdm.pos_categ_boissons"), restaurant.iface_available_categ_ids)
        self.assertEqual(
            restaurant.picking_type_id.default_location_src_id,
            self.env.ref("his_stock_mdm.loc_cafeteria"),
            "les boissons vendues au Restaurant sortent du meme stock que la Cafeteria",
        )

    def _comptoir(self):
        # Un compte comptoir est un utilisateur interne : sinon le refus viendrait d'un droit de lecture.
        return new_test_user(
            self.env, login="recette_comptoir", groups="base.group_user,his_stock_mdm.group_caisse_copy_center"
        )

    def test_un_comptoir_ne_change_pas_les_reglages_de_sa_caisse(self):
        comptoir = self._comptoir()
        # Liste de positions vide : sinon le coeur refuse deja, par accident, toute ecriture d'un non-responsable.
        self.copy_center.sudo().write({"tax_regime_selection": False, "fiscal_position_ids": [(5, 0, 0)]})
        for vals in (
            {"restrict_price_control": False},
            {"set_maximum_difference": False},
            {"his_group_ids": [(5, 0, 0)]},
            {"advanced_employee_ids": [(5, 0, 0)]},
        ):
            with self.subTest(vals), self.assertRaisesRegex(AccessError, "POS manager"):
                self.copy_center.with_user(comptoir).write(vals)
        self.copy_center.with_user(self.chef).write({"set_maximum_difference": False})

    def test_un_comptoir_ne_voit_que_les_ventes_de_sa_caisse(self):
        comptoir = self._comptoir()
        for caisse in (self.cafeteria, self.copy_center):
            caisse.open_ui()
        autre, sienne = self.cafeteria.current_session_id, self.copy_center.current_session_id
        Order = self.env["pos.order"]
        vals = {"amount_tax": 0, "amount_total": 0, "amount_paid": 0, "amount_return": 0}
        ventes = Order.create([{**vals, "session_id": s.id} for s in (autre, sienne)])
        both = [("id", "in", (autre | sienne).ids)]
        self.assertEqual(self.env["pos.session"].with_user(comptoir).search(both), sienne)
        self.assertEqual(self.env["pos.session"].with_user(self.chef).search(both), autre | sienne)
        self.assertEqual(Order.with_user(comptoir).search([("id", "in", ventes.ids)]), ventes[1])
        self.assertEqual(Order.with_user(self.chef).search([("id", "in", ventes.ids)]), ventes)
        with self.assertRaises(AccessError):
            autre.with_user(comptoir).write({"closing_notes": "x"})
        sienne.with_user(comptoir).write({"closing_notes": "x"})

    def test_une_caisse_sans_role_reste_ouverte_a_tous(self):
        self.cafeteria.sudo().his_group_ids = False
        self.cafeteria.open_ui()
        session = self.cafeteria.current_session_id
        self.assertTrue(self.env["pos.session"].with_user(self._comptoir()).search([("id", "=", session.id)]))
