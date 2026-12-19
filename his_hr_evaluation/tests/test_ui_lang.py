import os

import polib

from odoo.modules.module import get_module_path
from odoo.tests import tagged
from odoo.tools.translate import TranslationModuleReader

from .common import HisEvaluationCase


@tagged("post_install", "-at_install")
class TestEvaluationLang(HisEvaluationCase):
    def test_every_term_in_french_and_arabic(self):
        terms = {
            source
            for mod, _t, _n, _r, source, _v, _c in TranslationModuleReader(
                self.env.cr, modules=["his_hr_evaluation"], lang="en_US"
            )
            if mod == "his_hr_evaluation" and source
        }
        missing = []
        for lang in ("fr", "ar"):
            path = os.path.join(get_module_path("his_hr_evaluation"), "i18n", "%s.po" % lang)
            done = {e.msgid for e in polib.pofile(path) if e.msgstr and not e.obsolete}
            missing += ["%s: %r" % (lang, t) for t in sorted(terms - done)]
        self.assertFalse(missing, "Terms without translation:\n" + "\n".join(missing[:40]))

    def test_arabic_menu_loads(self):
        self.env["res.lang"]._activate_lang("ar_001")
        self.env["ir.module.module"].search([("name", "=", "his_hr_evaluation")])._update_translations(["ar_001"])
        self.addCleanup(self.env.registry.clear_cache)
        menu = self.env.ref("his_hr_evaluation.menu_his_evaluation_root").with_context(lang="ar_001")
        self.assertEqual(menu.name, "التقييمات السنوية")
