# Part of Odoo. See LICENSE file for full copyright and licensing details.
import ast
import base64
import inspect
import os

from odoo.modules.module import get_module_path
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tests.common import JsonRpcException

from ..controllers.main import HisMascotController
from ..hooks import uninstall_hook


@tagged("post_install", "-at_install")
class TestModule(TransactionCase):
    def test_assets_backend_only(self):
        # La garantie "absente du POS, du site et du portail" : rien hors du bundle backend.
        path = os.path.join(get_module_path("his_mascot"), "__manifest__.py")
        with open(path, encoding="utf-8") as f:
            manifest = ast.literal_eval(f.read())
        self.assertEqual(set(manifest["assets"]), {"web.assets_backend"})

    def test_uninstall_hook_removes_parameters(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("his_mascot.x", "1")
        icp.set_param("his_mascotte_other", "keep")
        uninstall_hook(self.env)
        self.assertFalse(icp.search([("key", "=like", "his_mascot.%")]))
        self.assertEqual(icp.get_param("his_mascotte_other"), "keep")

    def test_uninstall_hook_removes_guide_attachment(self):
        # le PDF du guide est une piece jointe : la retirer de la base n'efface pas ir_attachment
        self.env.company.his_mascot_guide_pdf = base64.b64encode(b"%PDF-1.4 x")
        Attachment = self.env["ir.attachment"].sudo()
        domain = [("res_model", "=", "res.company"), ("res_field", "=", "his_mascot_guide_pdf")]
        self.assertTrue(Attachment.search(domain))
        uninstall_hook(self.env)
        self.assertFalse(Attachment.search(domain))


@tagged("post_install", "-at_install")
class TestMessageRoute(HttpCase):
    def test_message_route_internal_only(self):
        new_test_user(self.env, login="mascot_emp", groups="base.group_user")
        new_test_user(self.env, login="mascot_portal", groups="base.group_portal")
        # anonyme : refuse
        with self.assertRaises(JsonRpcException):
            self.make_jsonrpc_request("/his_mascot/message", {"text": "bonjour"})
        self.authenticate("mascot_portal", "mascot_portal")
        with self.assertRaises(JsonRpcException):
            self.make_jsonrpc_request("/his_mascot/message", {"text": "bonjour"})
        self.authenticate("mascot_emp", "mascot_emp")
        reply = self.make_jsonrpc_request("/his_mascot/message", {"text": "zzz"})
        self.assertEqual(reply["kind"], "fallback")
        # Odoo ecarte les parametres inconnus (filter_kwargs) : la route ne voit jamais que le texte
        self.assertEqual(list(inspect.signature(HisMascotController.message).parameters), ["self", "text"])
        reply = self.make_jsonrpc_request("/his_mascot/message", {"text": "zzz", "res_id": 1})
        self.assertEqual(reply["kind"], "fallback")

    def test_employee_gets_tour_steps_over_rpc(self):
        # le navigateur appelle get_steps : un salarie sans droit de lecture sur le modele doit les recevoir
        new_test_user(self.env, login="mascot_emp2", groups="base.group_user")
        self.authenticate("mascot_emp2", "mascot_emp2")
        kw = {"model": "his.mascot.tour.step", "method": "get_steps", "args": [], "kwargs": {}}
        steps = self.make_jsonrpc_request("/web/dataset/call_kw/his.mascot.tour.step/get_steps", kw)
        self.assertIn(".o_grid_apps_menu__button", [s["selector"] for s in steps])
        kw = {"model": "his.mascot.tour.step", "method": "search_read", "args": [[]], "kwargs": {"fields": ["name"]}}
        with self.assertRaises(JsonRpcException):
            self.make_jsonrpc_request("/web/dataset/call_kw/his.mascot.tour.step/search_read", kw)
