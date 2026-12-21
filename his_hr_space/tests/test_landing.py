from odoo.tests import new_test_user, tagged

from .common import HisSpaceCase


@tagged("post_install", "-at_install")
class TestLanding(HisSpaceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.my_space = cls.env.ref("his_hr_space.action_server_his_space")
        cls.employee_user.group_ids |= cls.env.ref("his_hr_leave.group_hr_employee")
        cls.employee_user.sudo().write({"action_id": False, "his_landing_done": False})

    def _login(self, user):
        # ce que fait res.users._login : sur le compte lui-meme, en sudo
        user.with_user(user).sudo()._update_last_login()
        user.invalidate_recordset()

    def test_staff_lands_on_my_space_once(self):
        self._login(self.employee_user)
        self.assertEqual(self.employee_user.action_id.id, self.my_space.id)
        self.assertFalse(self.employee_user.is_redirect_home)
        # un admin la retire : on ne la remet pas a la connexion suivante
        self.employee_user.sudo().action_id = False
        self._login(self.employee_user)
        self.assertFalse(self.employee_user.action_id)

    def test_a_chosen_home_page_is_kept(self):
        chosen = self.env.ref("hr_holidays.hr_leave_action_my")
        self.employee_user.sudo().action_id = chosen.id
        self._login(self.employee_user)
        self.assertEqual(self.employee_user.action_id.id, chosen.id)

    def test_teachers_and_accounts_without_employee_keep_their_landing(self):
        portal = new_test_user(self.env, "his_landing_portal", groups="base.group_portal")
        bare = new_test_user(self.env, "his_landing_bare", groups="base.group_user,his_hr_leave.group_hr_employee")
        for user in (portal, bare):
            self._login(user)
            self.assertFalse(user.action_id, user.login)
