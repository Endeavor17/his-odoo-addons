"""Audit UX RH (2026-12-03), bug 4 : le Directeur ouvre chaque menu Formation
sans erreur d'acces (il n'a pas les droits Evenements)."""

from odoo.addons.his_hr_dossier.tests.common import his_open_action
from odoo.tests import tagged

from .common import HisTrainingCase


@tagged("post_install", "-at_install")
class TestFormationDirecteur(HisTrainingCase):
    def test_le_directeur_ouvre_chaque_menu_formation(self):
        session = self._ready()
        session.tag_ids = [
            (0, 0, {"name": "Tag (ui)", "category_id": self.env["event.tag.category"].create({"name": "C"}).id})
        ]
        self.assertFalse(self.director_user.has_group("event.group_event_registration_desk"))
        root = self.env.ref("his_hr_training.menu_his_training_root")
        self.env.invalidate_all()
        visible = self.env["ir.ui.menu"].with_user(self.director_user)._visible_menu_ids()
        menus = self.env["ir.ui.menu"].search([("parent_id", "=", root.id), ("action", "!=", False)])
        opened = []
        for menu in menus.filtered(lambda m: m.id in visible):
            xmlid = menu.action.get_external_id()[menu.action.id]
            his_open_action(self, self.director_user, xmlid)
            opened.append(xmlid)
        self.assertIn("his_hr_training.action_his_training_session", opened)
        # Les responsables de formation ont la fiche HIS complete (pas celle des evenements du coeur),
        # le Directeur garde la fiche en lecture seule.
        result = his_open_action(self, self.training_user, "his_hr_training.action_his_training_session")
        self.assertEqual(
            result["views"]["form"]["id"],
            self.env.ref("his_hr_training.event_event_view_form_his_training_session").id,
        )
        # Elle cree une session depuis la liste (fiche neuve, valeurs par defaut comprises).
        result = his_open_action(self, self.training_user, "his_hr_training.action_his_training_session", new=True)
        self.assertNotIn('create="0"', result["views"]["list"]["arch"])
        result = his_open_action(self, self.director_user, "his_hr_training.action_his_training_session")
        self.assertIn('create="False"', result["views"]["list"]["arch"])
        self.assertEqual(
            result["views"]["form"]["id"], self.env.ref("his_hr_training.event_event_view_form_his_session").id
        )
