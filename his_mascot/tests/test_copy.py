# Part of Odoo. See LICENSE file for full copyright and licensing details.
import os

import polib
from odoo.modules.module import get_module_path
from odoo.tests import TransactionCase, new_test_user, tagged

LINE_1_FR = "C'est noté. Je fais un rapport à M. Bounoua, DSI, avec les RH en copie..."
LINE_2_FR = "...bon, pour cette fois je ne dis rien."
PRIVACY_FR = "Ne partage aucune donnée personnelle ou professionnelle avec moi."
PRIVACY = "Do not share any personal or professional data with me."


@tagged("post_install", "-at_install")
class TestCopy(TransactionCase):
    def _po(self, lang):
        return polib.pofile(os.path.join(get_module_path("his_mascot"), "i18n", f"{lang}.po"))

    def test_joke_in_french(self):
        if not self.env["res.lang"]._lang_get("fr_FR"):
            self.env["res.lang"]._activate_lang("fr_FR")
            self.env["ir.module.module"]._load_module_terms(["his_mascot"], ["fr_FR"], overwrite=True)
        user = new_test_user(self.env, login="mascot_fr", groups="base.group_user", lang="fr_FR")
        pipe = self.env["his.mascot.pipeline"].with_user(user).with_context(lang="fr_FR")
        reply = pipe._reply(self.env.ref("his_mascot.badword_fr_07").name)
        self.assertEqual(reply["messages"], [LINE_1_FR, LINE_2_FR])
        # le repli livre est traduit lui aussi
        self.assertTrue(pipe._reply("zzz")["text"].startswith("Excuse mon ignorance"))

    def test_privacy_sentence_translated(self):
        for lang in ("fr", "ar"):
            entry = self._po(lang).find(PRIVACY)
            self.assertTrue(entry and entry.msgstr, lang)
        self.assertEqual(self._po("fr").find(PRIVACY).msgstr, PRIVACY_FR)

    def test_catalogues_complete(self):
        # chaque terme du module a sa traduction francaise ET arabe
        for lang in ("fr", "ar"):
            empty = [e.msgid for e in self._po(lang) if not e.msgstr and not e.obsolete]
            self.assertFalse(empty, f"{lang}.po: {empty[:5]}")
