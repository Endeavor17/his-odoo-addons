# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged

LINE_1 = "Noted. I am filing a report to Mr Bounoua, CIO, with HR in copy..."
LINE_2 = "...fine, this time I will say nothing."
FALLBACK = (
    "Please excuse my ignorance, the Digital Transformation team is working on adding more "
    "intelligence to me once capacity allows it."
)


@tagged("post_install", "-at_install")
class TestPipeline(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Les tests ne dependent pas des donnees livrees : on les archive.
        Word = cls.env["his.mascot.badword"]
        Word.search([]).active = False
        for name, lang in [
            ("con", "fr"),
            ("pute", "fr"),
            ("merde", "fr"),
            ("9a7ba", "dz_latn"),
            ("كلب", "ar"),
            ("ta gueule", "fr"),
            ("conne", "fr"),
        ]:
            Word.create({"name": name, "lang": lang})
        Answer = cls.env["his.mascot.answer"]
        Answer.search([("kind", "=", "scripted")]).active = False
        cls.leave = Answer.create(
            {
                "name": "Leave",
                "sequence": 20,
                "triggers": "conge\nleave request",
                "answer": "Leave answer",
                "link_url": "/odoo/action-1",
                "link_label": "Open",
            }
        )
        cls.leave_first = Answer.create(
            {"name": "Leave first", "sequence": 5, "triggers": "poser un conge", "answer": "First answer"}
        )
        cls.hello = Answer.create({"name": "Hello", "triggers": "merde alors\nbonjour", "answer": "Hi"})
        cls.pipe = cls.env["his.mascot.pipeline"]

    def test_profanity_matches(self):
        Word = self.env["his.mascot.badword"]
        for text in ["Merde", "MEEERDE !!", "t'es con", "9a7ba", "يا والكلب", "ta  gueule"]:
            self.assertTrue(Word._matches(text), text)

    def test_profanity_false_positives(self):
        Word = self.env["his.mascot.badword"]
        # "cone" ressemble a "conne" une fois les lettres doublees fondues : un mot de maths, pas une insulte
        for text in ["concours", "le député", "une dispute", "calcul", "connexion", "gueule de bois", "le cône"]:
            self.assertFalse(Word._matches(text), text)

    def test_seeded_list_spares_common_words(self):
        Word = self.env["his.mascot.badword"]
        Word.search([("active", "=", False)]).active = True
        for text in ["علم الحيوان", "le cône de révolution"]:
            self.assertFalse(Word._matches(text), text)
        self.assertTrue(Word._matches("يا حيوان"))

    def test_joke_reply(self):
        self.assertEqual(
            self.pipe._reply("merde"),
            {"kind": "joke", "messages": [LINE_1, LINE_2], "delay": 3000},
        )

    def test_joke_before_scripted(self):
        self.assertEqual(self.pipe._reply("merde alors")["kind"], "joke")

    def test_scripted_accent_insensitive(self):
        reply = self.pipe._reply("Comment poser un congé ?")
        self.assertEqual(reply["kind"], "scripted")
        self.assertEqual(reply["text"], "First answer")
        self.assertEqual(self.pipe._reply("congeler")["kind"], "fallback")

    def test_scripted_carries_link(self):
        reply = self.pipe._reply("Leave request please")
        self.assertEqual(
            reply,
            {
                "kind": "scripted",
                "text": "Leave answer",
                "link_url": "/odoo/action-1",
                "link_label": "Open",
                "tour_step_id": False,
            },
        )

    def test_fallback_paths(self):
        for text in ["", "   ", "x" * 501, "zzz unknown", None]:
            self.assertEqual(self.pipe._reply(text)["kind"], "fallback", repr(text)[:20])
        # 500 caracteres d'un mot connu : encore lu
        self.assertEqual(self.pipe._reply(("bonjour " * 70)[:500])["kind"], "scripted")

    def test_fallback_record_or_constant(self):
        record = self.env.ref("his_mascot.answer_fallback")
        record.answer = "Edited fallback"
        self.assertEqual(self.pipe._reply("zzz"), {"kind": "fallback", "text": "Edited fallback"})
        record.unlink()
        self.assertEqual(self.pipe._reply("zzz"), {"kind": "fallback", "text": FALLBACK})

    def test_nothing_logged(self):
        with self.assertNoLogs("odoo.addons.his_mascot"):
            self.pipe._reply("merde")
            self.pipe._reply("bonjour")
            self.pipe._reply("zzz")

    def test_link_url_constraint(self):
        for bad in ["javascript:alert(1)", "//evil.example", "http://x", "data:text/html,x"]:
            with self.assertRaises(ValidationError, msg=bad):
                self.leave.link_url = bad
                self.leave.flush_recordset()
        for good in ["/odoo/action-1", "https://his.edu.dz", False]:
            self.leave.link_url = good
            self.leave.flush_recordset()
