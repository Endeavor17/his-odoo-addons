# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import TransactionCase, tagged

from ..tools.text import ar_variants, has_phrase, normalize, tokens


@tagged("post_install", "-at_install")
class TestText(TransactionCase):
    def test_normalize(self):
        self.assertEqual(normalize("Déjà  VU"), "deja  vu")
        self.assertEqual(normalize("مَرْحَبـــا"), "مرحبا")
        self.assertEqual(normalize("إلى أين"), "الي اين")
        self.assertEqual(normalize("مدرسة"), "مدرسه")
        self.assertEqual(normalize("meeerde", collapse_runs=True), "merde")

    def test_tokens_keep_arabizi_digits(self):
        self.assertEqual(tokens("wach 9a7ba, 3lach?"), ["wach", "9a7ba", "3lach"])
        self.assertEqual(tokens("t'es_con"), ["t", "es", "con"])

    def test_has_phrase(self):
        self.assertTrue(has_phrase(["a", "b", "c"], ["b", "c"]))
        self.assertFalse(has_phrase(["a", "b", "c"], ["a", "c"]))
        self.assertFalse(has_phrase(["a"], []))

    def test_ar_variants(self):
        self.assertEqual(ar_variants("والكلب"), {"والكلب", "الكلب", "كلب"})
        self.assertEqual(ar_variants("الكلب"), {"الكلب", "كلب"})
        # pas de racine d'une lettre : "ول" reste "ول"
        self.assertEqual(ar_variants("ول"), {"ول"})
