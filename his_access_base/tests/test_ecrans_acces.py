# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Les ecrans qui disent d'ou viennent les droits : le poste, son onglet « Access », la fiche du compte."""

from lxml import etree
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestEcransAcces(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.role = cls.env["his.role"].create({"name": "ZZ Storekeeper"})
        cls.job = cls.env["hr.job"].create({"name": "ZZ Storekeeper Post", "role_ids": [(6, 0, cls.role.ids)]})
        cls.admin = new_test_user(cls.env, "zz_ecrans_admin", groups="base.group_user,base.group_erp_manager")
        cls.rh = new_test_user(cls.env, "zz_ecrans_rh", groups="hr.group_hr_manager")

    def test_user_page_shows_the_post_and_its_roles(self):
        user = new_test_user(self.env, "zz_ecrans_agent")
        fiche = user.with_user(self.admin)
        self.assertFalse(fiche.his_job_id)

        self.env["hr.employee"].create({"name": "Agent", "user_id": user.id, "job_id": self.job.id})

        fiche.invalidate_recordset()
        self.assertEqual(fiche.his_job_id, self.job)
        self.assertEqual(fiche.his_job_role_ids, self.role)
        self.assertFalse(fiche.his_standin_role_ids)

    def test_new_user_form_opens(self):
        self.assertFalse(Form(self.env["res.users"], "base.view_users_form").his_job_id)

    def _onglet_acces(self, user):
        arch = self.env["hr.job"].with_user(user).get_view(self.env.ref("hr.view_hr_job_form").id, "form")["arch"]
        return etree.fromstring(arch).xpath("//notebook/page[@name='his_access']//field[@name='role_ids']")

    def test_job_form_has_an_access_tab_for_the_access_administrator_only(self):
        self.assertTrue(self._onglet_acces(self.admin))
        self.assertFalse(self._onglet_acces(self.rh))

    def test_job_positions_sit_beside_business_roles(self):
        menu = self.env.ref("his_access_base.menu_his_job_position")
        self.assertEqual(menu.parent_id, self.env.ref("his_access_base.menu_his_role").parent_id)
        self.assertIn(menu.id, self.env["ir.ui.menu"].with_user(self.admin)._visible_menu_ids())
        self.assertNotIn(menu.id, self.env["ir.ui.menu"].with_user(self.rh)._visible_menu_ids())
