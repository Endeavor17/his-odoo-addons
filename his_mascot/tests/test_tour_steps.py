# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestTourSteps(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Step = cls.env["his.mascot.tour.step"]
        Step.search([]).active = False
        cls.group = cls.env["res.groups"].create({"name": "Mascot test group"})
        cls.open = Step.create({"name": "Open", "selector": ".a", "sequence": 20})
        cls.first = Step.create({"name": "First", "selector": ".b", "sequence": 10, "open_apps": True})
        cls.restricted = Step.create(
            {"name": "Restricted", "selector": ".c", "sequence": 30, "group_ids": [(6, 0, cls.group.ids)]}
        )
        cls.archived = Step.create({"name": "Archived", "selector": ".d", "sequence": 5, "active": False})
        cls.plain = new_test_user(cls.env, login="mascot_plain", groups="base.group_user")
        cls.member = new_test_user(cls.env, login="mascot_member", groups="base.group_user")
        cls.member.group_ids = [(4, cls.group.id)]

    def _titles(self, user):
        # comme un appel du navigateur : le contexte porte la langue de l'utilisateur
        steps = self.env["his.mascot.tour.step"].with_user(user).with_context(lang=user.lang).get_steps()
        return [s["title"] for s in steps]

    def test_order_groups_archived(self):
        self.assertEqual(self._titles(self.plain), ["First", "Open"])
        self.assertEqual(self._titles(self.member), ["First", "Open", "Restricted"])

    def test_implied_group_counts(self):
        # un groupe implique (ici par heritage) suffit
        child = self.env["res.groups"].create({"name": "Mascot child", "implied_ids": [(4, self.group.id)]})
        other = new_test_user(self.env, login="mascot_child", groups="base.group_user")
        other.group_ids = [(4, child.id)]
        self.assertIn("Restricted", self._titles(other))

    def test_keys(self):
        step = self.env["his.mascot.tour.step"].with_user(self.plain).get_steps()[0]
        self.assertEqual(
            step,
            {
                "id": self.first.id,
                "title": "First",
                "body": "",
                "selector": ".b",
                "position": "bottom",
                "open_apps": True,
            },
        )

    def test_french_title(self):
        if not self.env["res.lang"]._lang_get("fr_FR"):
            self.env["res.lang"]._activate_lang("fr_FR")
        self.first.with_context(lang="fr_FR").name = "Premier"
        self.plain.lang = "fr_FR"
        self.assertEqual(self._titles(self.plain)[0], "Premier")

    def test_seeded_steps(self):
        steps = [self.env.ref(f"his_mascot.{x}") for x in ("step_apps", "step_my_space", "step_discuss")]
        self.assertEqual([s.open_apps for s in steps], [False, True, True])
        self.assertEqual(self.env.ref("his_mascot.step_guide").selector, ".o_his_mascot_guide")
