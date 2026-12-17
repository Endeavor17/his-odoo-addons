# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Hors des equipes de maintenance, ni demandes ni parc (decision du 2026-12-17)."""

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestHorsEquipe(TransactionCase):
    def test_rh_et_salaries_ne_lisent_ni_demandes_ni_parc(self):
        Users = self.env["res.users"].with_context(no_reset_password=True)
        rh = Users.create(
            {
                "name": "RH Parc",
                "login": "zz_rh_parc",
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id, self.env.ref("hr.group_hr_user").id])],
            }
        )
        manager = Users.create(
            {
                "name": "Chef Maintenance",
                "login": "zz_chef_maint",
                "group_ids": [(6, 0, self.env.ref("maintenance_university.group_maintenance_manager").ids)],
            }
        )
        equipment = self.env["maintenance.equipment"].create({"name": "Chaudiere"})
        building = self.env["maintenance.building"].create({"name": "Bat Parc"})
        category = self.env["maintenance.category"].create({"name": "Cat Parc"})
        request = self.env["maintenance.request"].create(
            {
                "name": "Fuite",
                "equipment_id": equipment.id,
                "building_id": building.id,
                "maintenance_category_id": category.id,
            }
        )
        self.assertFalse(rh.has_group("maintenance.group_equipment_manager"))
        self.assertFalse(self.env["maintenance.request"].with_user(rh).search([("id", "=", request.id)]))
        self.assertFalse(self.env["maintenance.equipment"].with_user(rh).search([("id", "=", equipment.id)]))
        self.assertTrue(self.env["maintenance.request"].with_user(manager).search([("id", "=", request.id)]))
        self.assertTrue(self.env["maintenance.equipment"].with_user(manager).search([("id", "=", equipment.id)]))
