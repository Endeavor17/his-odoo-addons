"""Audit UX RH (2026-12-03), bug 3 : le questionnaire QVP s'ouvre dans
la langue de l'invite."""

from odoo.addons.his_hr_dossier.tests.common import his_french
from odoo.tests import tagged

from .common import HisQvpCase


@tagged("post_install", "-at_install")
class TestLangue(HisQvpCase):
    def test_questionnaire_dans_la_langue_de_l_invite(self):
        his_french(self, "his_hr_qvp")
        self.env["res.lang"]._activate_lang("ar_001")
        self.employee_user.lang = "fr_FR"
        campaign = self._campaign(self.employee)
        inp = self._answer_of(campaign, self.employee).sudo().user_input_id
        self.assertEqual(inp.lang_id.code, "fr_FR")


@tagged("post_install", "-at_install")
class TestArabe(HisQvpCase):
    """Audit UX RH, bug 12 : aucun ar.po, un utilisateur arabe voyait chaque
    libelle HIS en anglais dans un Odoo arabe."""

    MODULES = (
        "his_hr_base",
        "his_hr_dossier",
        "his_hr_lifecycle",
        "his_hr_leave",
        "his_hr_recruitment",
        "his_hr_time",
        "his_hr_pay",
        "his_hr_training",
        "his_hr_mobility",
        "his_hr_qvp",
    )

    def test_chaque_terme_rh_a_sa_traduction_arabe(self):
        import os

        import polib
        from odoo.modules.module import get_module_path
        from odoo.tools.translate import TranslationModuleReader

        manquants = []
        for module in self.MODULES:
            termes = {
                source
                for mod, _t, _n, _r, source, _v, _c in TranslationModuleReader(
                    self.env.cr, modules=[module], lang="en_US"
                )
                if mod == module and source
            }
            chemin = os.path.join(get_module_path(module), "i18n", "ar.po")
            if not os.path.exists(chemin):
                manquants.append("%s: pas de i18n/ar.po (%s termes)" % (module, len(termes)))
                continue
            traduits = {e.msgid for e in polib.pofile(chemin) if e.msgstr and not e.obsolete}
            manquants += ["%s: %r" % (module, s) for s in sorted(termes - traduits)]
        self.assertFalse(manquants, "Termes sans traduction arabe :\n" + "\n".join(manquants[:40]))

    def test_les_traductions_arabes_se_chargent(self):
        self.env["res.lang"]._activate_lang("ar_001")
        self.env["ir.module.module"].search([("name", "in", self.MODULES)])._update_translations(["ar_001"])
        self.addCleanup(self.env.registry.clear_cache)
        menu = self.env.ref("his_hr_dossier.menu_hr_files_root").with_context(lang="ar_001")
        self.assertEqual(menu.name, "ملفات الموارد البشرية")
