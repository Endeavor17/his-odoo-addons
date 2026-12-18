# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, new_test_user, tagged

from .test_guide import PDF


@tagged("post_install", "-at_install")
class TestSettings(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.emp = new_test_user(cls.env, login="mascot_emp", groups="base.group_user")
        cls.other = new_test_user(cls.env, login="mascot_other", groups="base.group_user")
        cls.env.company.his_mascot_guide_pdf = False

    def test_own_flags_only(self):
        Settings = self.env["res.users.settings"]
        mine = Settings._find_or_create_for_user(self.emp).with_user(self.emp)
        mine.set_res_users_settings({"his_mascot_onboarding_done": True, "his_mascot_display": "minimized"})
        self.assertTrue(mine.his_mascot_onboarding_done)
        self.assertEqual(mine.his_mascot_display, "minimized")
        theirs = Settings._find_or_create_for_user(self.other).with_user(self.emp)
        with self.assertRaises(AccessError):
            theirs.set_res_users_settings({"his_mascot_onboarding_done": True})

    def test_session_info(self):
        self.authenticate("mascot_emp", "mascot_emp")
        info = self.make_jsonrpc_request("/web/session/get_session_info")
        self.assertEqual(info["his_mascot"], {"has_guide": False, "llm": False})
        self.assertIn("his_mascot_onboarding_done", info["user_settings"])
        self.env["res.config.settings"].create({"his_mascot_guide_pdf": base64.b64encode(PDF)}).execute()
        info = self.make_jsonrpc_request("/web/session/get_session_info")
        self.assertTrue(info["his_mascot"]["has_guide"])

    def test_portal_has_no_mascot_info(self):
        new_test_user(self.env, login="mascot_portal", groups="base.group_portal")
        self.authenticate("mascot_portal", "mascot_portal")
        info = self.make_jsonrpc_request("/web/session/get_session_info")
        self.assertNotIn("his_mascot", info)

    def test_fallback_message_from_settings(self):
        settings = self.env["res.config.settings"].create({})
        self.assertEqual(settings.his_mascot_fallback_id, self.env.ref("his_mascot.answer_fallback"))
        settings.his_mascot_fallback_message = "Edited in Settings"
        settings.execute()
        self.assertEqual(self.env["his.mascot.pipeline"]._fallback()["text"], "Edited in Settings")
