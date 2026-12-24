# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Magasins par nature d'article (2026-12-24) : entree, sortie, reappro d'un comptoir."""

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestMagasins(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.stock = cls.env.ref("stock.warehouse0").lot_stock_id
        cls.cleaning = cls.env.ref("his_stock_mdm.loc_store_cleaning")
        cls.paper = cls.env.ref("his_stock_mdm.loc_store_paper")
        cls.keeper = new_test_user(cls.env, login="magasins-keeper", groups="stock.group_stock_user")
        cls.manager = new_test_user(cls.env, login="magasins-manager", groups="stock.group_stock_manager")

    def _product(self, categ):
        return self.env["product.product"].create(
            {
                "name": "Test magasin " + categ,
                "categ_id": self.env.ref("his_stock_mdm." + categ).id,
                "type": "consu",
                "is_storable": True,
                "list_price": 10,
            }
        )

    def _transfer(self, product, picking_type, source, dest):
        picking = (
            self.env["stock.picking"]
            .with_user(self.keeper)
            .create(
                {
                    "picking_type_id": picking_type.id,
                    "location_id": source.id,
                    "location_dest_id": dest.id,
                    "move_ids": [
                        (
                            0,
                            0,
                            {
                                "product_id": product.id,
                                "product_uom_qty": 10,
                                "location_id": source.id,
                                "location_dest_id": dest.id,
                            },
                        )
                    ],
                }
            )
        )
        picking.action_confirm()
        picking.action_assign()
        return picking

    def test_receipt_stores_cleaning_items_only(self):
        warehouse = self.env.ref("stock.warehouse0")
        suppliers = self.env.ref("stock.stock_location_suppliers")
        for categ, expected in (("categ_menage", self.cleaning), ("categ_copy_bureautique", self.stock)):
            picking = self._transfer(self._product(categ), warehouse.in_type_id, suppliers, self.stock)
            self.assertEqual(picking.move_line_ids.location_dest_id, expected)

    def test_internal_use_takes_from_the_store(self):
        product = self._product("categ_menage")
        self.env["stock.quant"]._update_available_quantity(product, self.cleaning, 30)
        picking_type = self.env.ref("his_stock_mdm.picking_type_internal_use")
        picking = self._transfer(product, picking_type, self.cleaning, picking_type.default_location_dest_id)
        picking.move_ids.picked = True
        # Une sortie sans vente reste a deux : le magasinier prepare, un responsable valide.
        with self.assertRaises(AccessError), self.cr.savepoint():
            picking.button_validate()
        picking.with_user(self.manager).button_validate()
        self.assertEqual(picking.state, "done")
        self.assertEqual(product.with_context(location=self.cleaning.id).qty_available, 20)

    def test_a_counter_is_supplied_from_a_store(self):
        product = self._product("categ_copy_bureautique")
        self.env["stock.quant"]._update_available_quantity(product, self.paper, 30)
        picking = self._transfer(
            product,
            self.env.ref("his_stock_mdm.picking_type_reappro_copy_center"),
            self.stock,
            self.env.ref("his_stock_mdm.loc_copy_center"),
        )
        self.assertEqual(picking.state, "assigned")
        self.assertEqual(picking.move_line_ids.location_id, self.paper)
