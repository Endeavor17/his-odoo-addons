# Part of Odoo. See LICENSE file for full copyright and licensing details.
import importlib.util
import os

from odoo.exceptions import AccessError, ValidationError
from odoo.modules.module import get_module_path
from odoo.tests import HttpCase, new_test_user, tagged

from ..hooks import uninstall_hook
from .common import enable_llm

SECRET = "sk-test-NEVER-SHOWN-4242"  # noqa: S105 (fausse cle de test)
WHO_V1 = (
    "I am Zellij, the welcome guide of the HIS portal. I can show you around and open the guide. "
    "I cannot see any of your data."
)
WHO_V3 = (
    "I am Zellij, the welcome guide of the HIS portal. I can show you your own leave, requests and to-dos, "
    "and only what you can already open."
)
STEP_V1 = "Your own corner: leave, payslips, documents and requests."
STEP_V3 = "Your own corner: leave, to-dos and requests."


def _migration(version="19.0.2.0.0"):
    path = os.path.join(get_module_path("his_mascot"), "migrations", version, "post-migrate.py")
    spec = importlib.util.spec_from_file_location(f"his_mascot_post_migrate_{version.replace('.', '_')}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@tagged("post_install", "-at_install")
class TestLlmSettings(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.emp = new_test_user(cls.env, login="mascot_llm_emp", groups="base.group_user")
        new_test_user(cls.env, login="mascot_llm_admin", groups="base.group_user,base.group_system")
        cls.icp = cls.env["ir.config_parameter"].sudo()
        cls.pipe = cls.env["his.mascot.pipeline"]

    def test_key_never_comes_back(self):
        self.icp.set_param("his_mascot.llm_api_key", SECRET)
        Settings = self.env["res.config.settings"]
        self.assertNotIn(SECRET, str(Settings.default_get(list(Settings._fields))))
        settings = Settings.create({})
        self.assertFalse(settings.his_mascot_llm_api_key)
        self.assertTrue(settings.his_mascot_llm_key_set)
        self.assertNotIn(SECRET, str(settings.read()))
        self.authenticate("mascot_llm_admin", "mascot_llm_admin")
        info = self.make_jsonrpc_request("/web/session/get_session_info")
        self.assertNotIn(SECRET, str(info))
        self.assertNotIn("llm_base_url", str(info))

    def test_empty_field_keeps_key(self):
        self.icp.set_param("his_mascot.llm_api_key", SECRET)
        self.env["res.config.settings"].create({}).execute()
        self.assertEqual(self.icp.get_param("his_mascot.llm_api_key"), SECRET)
        settings = self.env["res.config.settings"].create({"his_mascot_llm_api_key": "sk-new"})
        settings.execute()
        self.assertEqual(self.icp.get_param("his_mascot.llm_api_key"), "sk-new")
        # la table temporaire des reglages ne garde pas la cle
        self.env.cr.execute("SELECT his_mascot_llm_api_key FROM res_config_settings WHERE id = %s", [settings.id])
        self.assertFalse(self.env.cr.fetchone()[0])

    def test_clear_key(self):
        self.icp.set_param("his_mascot.llm_api_key", SECRET)
        self.env["res.config.settings"].create({}).action_his_mascot_clear_llm_key()
        self.assertFalse(self.icp.get_param("his_mascot.llm_api_key"))

    def test_clear_key_admin_only(self):
        # appel RPC direct sur un enregistrement vide : aucune operation ORM ne verifie les droits a sa place
        self.icp.set_param("his_mascot.llm_api_key", SECRET)
        with self.assertRaises(AccessError):
            self.env["res.config.settings"].with_user(self.emp).action_his_mascot_clear_llm_key()
        self.assertEqual(self.icp.get_param("his_mascot.llm_api_key"), SECRET)

    def test_base_url_scheme(self):
        with self.assertRaises(ValidationError):
            self.env["res.config.settings"].create({"his_mascot_llm_base_url": "ftp://x"})
        settings = self.env["res.config.settings"].create({"his_mascot_llm_base_url": "http://ollama:11434/v1"})
        settings.execute()
        self.assertEqual(self.icp.get_param("his_mascot.llm_base_url"), "http://ollama:11434/v1")

    def test_non_admin_cannot_read_key(self):
        self.icp.set_param("his_mascot.llm_api_key", SECRET)
        with self.assertRaises(AccessError):
            self.env["ir.config_parameter"].with_user(self.emp).get_param("his_mascot.llm_api_key")

    def test_llm_config_none_cases(self):
        enable_llm(self.env)
        config = self.pipe._llm_config()
        self.assertNotIn("model", config)
        self.assertEqual((config["timeout"], config["max_tokens"], config["concurrent"]), (8, 300, 2))
        self.assertEqual((config["hourly"], config["daily"]), (20, 500))
        enable_llm(self.env, base_url=" ")
        self.assertIsNone(self.pipe._llm_config())
        enable_llm(self.env, base_url="javascript:alert(1)")
        self.assertIsNone(self.pipe._llm_config())
        enable_llm(self.env)
        self.icp.set_param("his_mascot.llm_enabled", False)
        self.assertIsNone(self.pipe._llm_config())

    def test_default_base_url(self):
        enable_llm(self.env)
        self.icp.set_param("his_mascot.llm_base_url", False)
        self.assertEqual(self.pipe._llm_config()["base_url"], "https://integrate.api.nvidia.com/v1")

    def test_no_model_field(self):
        # un seul modele dans les reglages : remplace par la liste his.mascot.llm.model
        self.assertNotIn("his_mascot_llm_model", self.env["res.config.settings"]._fields)
        enable_llm(self.env)
        self.icp.set_param("his_mascot.llm_enabled", False)
        self.assertIsNone(self.pipe._llm_config())

    def test_llm_flag_follows_groups(self):
        group = enable_llm(self.env)
        self.assertFalse(self.pipe._llm_on_for(self.emp))
        self.authenticate("mascot_llm_emp", "mascot_llm_emp")
        self.assertFalse(self.make_jsonrpc_request("/web/session/get_session_info")["his_mascot"]["llm"])
        wider = self.env["res.groups"].create({"name": "Implies pilot (test)", "implied_ids": [(4, group.id)]})
        self.emp.group_ids |= wider
        self.assertTrue(self.pipe._llm_on_for(self.emp))
        self.assertTrue(self.make_jsonrpc_request("/web/session/get_session_info")["his_mascot"]["llm"])
        self.env.company.his_mascot_llm_group_ids = False
        self.assertFalse(self.pipe._llm_on_for(self.emp))

    def test_uninstall_hook_removes_llm_params(self):
        enable_llm(self.env)
        self.env["res.config.settings"].create({"his_mascot_llm_timeout": 5}).execute()
        uninstall_hook(self.env)
        self.assertFalse(self.icp.search([("key", "=like", "his_mascot.llm_%")]))

    def _activate(self, code):
        if not self.env["res.lang"]._lang_get(code):
            self.env["res.lang"]._activate_lang(code)

    def test_migration_keeps_edited_records(self):
        self._activate("fr_FR")
        self._activate("ar_001")
        who = self.env.ref("his_mascot.answer_who").with_context(lang="en_US")
        step = self.env.ref("his_mascot.step_my_space").with_context(lang="en_US")
        who.answer, step.body = WHO_V1, STEP_V1
        _migration().migrate(self.env.cr, "19.0.1.0.0")
        self.env.invalidate_all()
        self.assertEqual(who.answer, WHO_V3)
        self.assertEqual(step.body, STEP_V3)
        self.assertIn("tes propres congés", who.with_context(lang="fr_FR").answer)
        self.assertIn("tâches", step.with_context(lang="fr_FR").body)
        self.assertIn("إجازاتك وطلباتك", who.with_context(lang="ar_001").answer)
        self.assertNotIn("الرواتب", step.with_context(lang="ar_001").body)
        # un texte modifie par un admin est garde
        who.answer = "Edited by an admin"
        step.body = "Edited stop"
        _migration().migrate(self.env.cr, "19.0.1.0.0")
        self.env.invalidate_all()
        self.assertEqual(who.answer, "Edited by an admin")
        self.assertEqual(step.body, "Edited stop")

    def test_migration_keeps_a_french_edit(self):
        self._activate("fr_FR")
        self._activate("ar_001")
        who = self.env.ref("his_mascot.answer_who")
        who.with_context(lang="en_US").answer = WHO_V1
        migration = _migration()
        v1 = next(item for item in migration.REWRITES if item[0] == "his_mascot.answer_who")
        who.update_field_translations("answer", {"ar_001": v1[5]["ar"], "fr_FR": "Texte écrit par un admin"})
        migration.migrate(self.env.cr, "19.0.1.0.0")
        self.env.invalidate_all()
        self.assertEqual(who.with_context(lang="fr_FR").answer, "Texte écrit par un admin")
        self.assertEqual(who.with_context(lang="en_US").answer, WHO_V3)
        self.assertTrue(
            who.with_context(lang="ar_001").answer.startswith("أنا زليج، مرشدة الترحيب في بوابة HIS. يمكنني أن أريك")
        )

    def test_rename_migration_renames_every_language(self):
        self._activate("fr_FR")
        self._activate("ar_001")
        who = self.env.ref("his_mascot.answer_who").with_context(lang="en_US")
        step = self.env.ref("his_mascot.step_my_space").with_context(lang="en_US")
        who.answer = "I am Zellij, the guide."
        who.update_field_translations("answer", {"fr_FR": "Je suis Zellij.", "ar_001": "أنا زليج."})
        step.name = "Zellij shows the way"
        step.body = "Untouched text"
        action = self.env.ref("his_mascot.his_mascot_helper_action")
        self.env.flush_all()
        # aide = html traduit par termes : on pose la valeur francaise telle qu'une ancienne base la porte
        self.env.cr.execute(
            "UPDATE ir_act_window SET help = help || jsonb_build_object('fr_FR', %s::text) WHERE id = %s",
            ["<p>Ce que Zellij peut répondre.</p>", action.id],
        )
        _migration("19.0.2.2.0").migrate(self.env.cr, "19.0.2.1.0")
        self.env.invalidate_all()
        self.assertEqual(who.answer, "I am Oblivious, the guide.")
        self.assertEqual(who.with_context(lang="fr_FR").answer, "Je suis Oblivious.")
        self.assertEqual(who.with_context(lang="ar_001").answer, "أنا أوبليفيوس.")
        self.assertEqual(step.name, "Oblivious shows the way")
        self.assertEqual(step.body, "Untouched text")
        self.assertIn("Ce que Oblivious peut", action.with_context(lang="fr_FR").help)
