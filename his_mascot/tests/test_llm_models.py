# Part of Odoo. See LICENSE file for full copyright and licensing details.
import importlib.util
import os
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError
from odoo.modules.module import get_module_path
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import convert_file, mute_logger
from psycopg2 import IntegrityError

from ..tools import llm
from .common import enable_llm

QWEN = "qwen/qwen4-35b-a3b"
MINIMAX = "minimaxai/minimax-m3.1-flash"
LIST = "odoo.addons.his_mascot.tools.llm.list_models"


def _migration():
    path = os.path.join(get_module_path("his_mascot"), "migrations", "19.0.2.1.0", "post-migrate.py")
    spec = importlib.util.spec_from_file_location("his_mascot_post_migrate_v21", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@tagged("post_install", "-at_install")
class TestLlmModels(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.emp = new_test_user(cls.env, login="mascot_models_emp", groups="base.group_user")
        cls.Model = cls.env["his.mascot.llm.model"]
        cls.icp = cls.env["ir.config_parameter"].sudo()
        cls.qwen = cls.env.ref("his_mascot.llm_model_qwen")
        cls.minimax = cls.env.ref("his_mascot.llm_model_minimax")

    def _mark(self, record, minutes=5, reason="timeout"):
        now = fields.Datetime.now()
        record.write(
            {
                "down_until": now + timedelta(minutes=minutes),
                "down_since": now - timedelta(hours=1),
                "down_reason": reason,
            }
        )

    def test_reasons_match_the_client(self):
        codes = [code for code, _label in self.Model._fields["down_reason"].selection]
        self.assertEqual(codes, [*llm.MODEL_LEVEL, *llm.PROVIDER_LEVEL])

    def test_default_list_order(self):
        self.assertEqual(self.Model._usable().mapped("name"), [QWEN, MINIMAX])

    def test_usable_skips_down_and_missing(self):
        self._mark(self.qwen)
        self.assertEqual(self.Model._usable().mapped("name"), [MINIMAX])
        self._mark(self.qwen, minutes=-1)
        self.assertEqual(self.Model._usable().mapped("name"), [QWEN, MINIMAX])
        self.minimax.missing = True
        self.assertEqual(self.Model._usable().mapped("name"), [QWEN])

    def test_status_texts(self):
        self.assertEqual(self.qwen.status, "Working")
        self._mark(self.qwen)
        self.assertTrue(self.qwen.status.startswith("Down since"), self.qwen.status)
        self.assertIn("No reply in time", self.qwen.status)
        self._mark(self.qwen, minutes=-1, reason="key_refused")
        self.assertTrue(self.qwen.status.startswith("Retrying"), self.qwen.status)
        self.assertIn("Key refused", self.qwen.status)
        self.minimax.missing = True
        self.assertEqual(self.minimax.status, "Not in the provider's list")

    def test_rename_clears_marks(self):
        self._mark(self.qwen)
        self.qwen.missing = True
        self.qwen.name = "qwen/another"
        self.assertEqual(
            (self.qwen.down_until, self.qwen.down_since, self.qwen.down_reason, self.qwen.missing),
            (False, False, False, False),
        )

    def test_name_unique_and_stripped(self):
        record = self.Model.create({"name": "  x/y "})
        self.assertEqual(record.name, "x/y")
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError), self.env.cr.savepoint():
            self.Model.create({"name": "x/y"})

    def test_employee_cannot_read(self):
        with self.assertRaises(AccessError):
            self.Model.with_user(self.emp).search([])

    def test_usable_for_an_employee(self):
        # le pipeline lit la liste pour tout le monde : sudo dedans
        self.assertEqual(self.Model.with_user(self.emp)._usable().mapped("name"), [QWEN, MINIMAX])

    def test_config_none_without_rows(self):
        enable_llm(self.env)
        pipe = self.env["his.mascot.pipeline"]
        self.assertTrue(pipe._llm_config())
        self.Model.search([]).unlink()
        self.assertIsNone(pipe._llm_config())

    def test_settings_change_clears_marks(self):
        enable_llm(self.env)
        self._mark(self.qwen)
        self.env["res.config.settings"].create({}).execute()
        self.assertTrue(self.qwen.down_until, "nothing changed: marks kept")
        self.env["res.config.settings"].create({"his_mascot_llm_api_key": "a-new-test-key"}).execute()
        self.assertFalse(self.qwen.down_until)
        self._mark(self.qwen)
        self.minimax.missing = True
        self.env["res.config.settings"].create({"his_mascot_llm_base_url": "https://llm.invalid/v2"}).execute()
        self.assertFalse(self.qwen.down_until)
        self.assertFalse(self.minimax.missing)
        self._mark(self.qwen)
        self.env["res.config.settings"].create({"his_mascot_llm_enabled": False}).execute()
        self.assertFalse(self.qwen.down_until)

    def test_migration_param_goes_first(self):
        self.icp.set_param("his_mascot.llm_model", "other/model")
        _migration().migrate(self.env.cr, "19.0.2.0.0")
        self.env.invalidate_all()
        self.assertEqual(self.Model._usable().mapped("name"), ["other/model", QWEN, MINIMAX])
        self.assertFalse(self.icp.get_param("his_mascot.llm_model"))

    def test_migration_param_already_listed(self):
        self.icp.set_param("his_mascot.llm_model", MINIMAX)
        _migration().migrate(self.env.cr, "19.0.2.0.0")
        self.env.invalidate_all()
        self.assertEqual(self.Model._usable().mapped("name"), [QWEN, MINIMAX])
        self.assertFalse(self.icp.get_param("his_mascot.llm_model"))

    def test_migration_without_param(self):
        self.icp.set_param("his_mascot.llm_model", False)
        _migration().migrate(self.env.cr, "19.0.2.0.0")
        self.env.invalidate_all()
        self.assertEqual(self.Model._usable().mapped("name"), [QWEN, MINIMAX])

    def test_cron_marks_missing(self):
        enable_llm(self.env)
        with patch(LIST, return_value={QWEN, "someone/else"}) as listed:
            self.Model._cron_check_models()
        self.assertEqual(listed.call_args.args, ("http://llm.invalid/v1", "test-key", 10))
        self.assertEqual((self.qwen.missing, self.minimax.missing), (False, True))
        self.assertEqual(self.Model._usable().mapped("name"), [QWEN])
        with patch(LIST, return_value={QWEN, MINIMAX}):
            self.Model._cron_check_models()
        self.assertEqual((self.qwen.missing, self.minimax.missing), (False, False))

    def test_cron_ignores_a_failed_check(self):
        enable_llm(self.env)
        self.minimax.missing = True
        with patch(LIST, return_value=None):
            self.Model._cron_check_models()
        # un fournisseur sans /models, ou en panne, ne punit ni ne gracie personne
        self.assertEqual((self.qwen.missing, self.minimax.missing), (False, True))

    def test_cron_off_does_nothing(self):
        enable_llm(self.env)
        self.icp.set_param("his_mascot.llm_enabled", False)
        with patch(LIST) as listed:
            self.Model._cron_check_models()
        listed.assert_not_called()

    def test_cron_record(self):
        cron = self.env.ref("his_mascot.ir_cron_check_models")
        self.assertEqual((cron.interval_number, cron.interval_type, cron.active), (1, "hours", True))
        self.assertEqual(cron.code.strip(), "model._cron_check_models()")

    def test_deleted_default_stays_deleted(self):
        # staging met a jour le module a chaque demarrage : un modele retire par un admin ne doit pas revenir
        self.minimax.unlink()
        convert_file(self.env, "his_mascot", "data/his_mascot_llm_model_data.xml", {}, mode="update")
        self.assertFalse(self.Model.search_count([("name", "=", MINIMAX)]))

    def test_migration_creates_the_defaults(self):
        # a la mise a jour depuis 19.0.2.0.0 la table est neuve et le fichier de donnees ne cree rien
        self.Model.search([]).unlink()
        self.icp.set_param("his_mascot.llm_model", "other/model")
        _migration().migrate(self.env.cr, "19.0.2.0.0")
        self.env.invalidate_all()
        self.assertEqual(self.Model._usable().mapped("name"), ["other/model", QWEN, MINIMAX])
        self.assertEqual(self.env.ref("his_mascot.llm_model_qwen").name, QWEN)

    def test_remove_key_clears_marks(self):
        self._mark(self.qwen)
        self.env["res.config.settings"].create({}).action_his_mascot_clear_llm_key()
        self.assertFalse(self.qwen.down_until)
