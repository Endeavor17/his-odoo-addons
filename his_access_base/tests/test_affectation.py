# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Qui donne un poste, et donc ses droits : jamais a soi, et un poste reserve par l'administrateur des droits.

Tests en with_user() : un officier RH, pas le superutilisateur.
"""

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestAffectation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.annuaire = cls.env.ref("his_access_base.group_annuaire")
        interne = cls.env.ref("base.group_user")
        Users = cls.env["res.users"].with_context(no_reset_password=True)

        def user(login, *groups):
            return Users.create({"name": login, "login": login, "group_ids": [(6, 0, [interne.id, *groups])]})

        cls.rh = user("zz_aff_rh", cls.env.ref("hr.group_hr_user").id)
        cls.rh2 = user("zz_aff_rh2", cls.env.ref("hr.group_hr_user").id)
        # l'administrateur des droits ouvre aussi les fiches salaries
        cls.admin_droits = user(
            "zz_aff_admin", cls.env.ref("base.group_erp_manager").id, cls.env.ref("hr.group_hr_user").id
        )
        cls.env["hr.employee"].create({"name": "RH", "user_id": cls.rh.id})
        role = cls.env["his.role"].create({"name": "Role direction (test)", "group_ids": [(6, 0, cls.annuaire.ids)]})
        cls.direction = cls.env["hr.job"].create(
            {"name": "Direction (test)", "role_ids": [(6, 0, role.ids)], "his_reserved_assignment": True}
        )
        cls.ordinaire = cls.env["hr.job"].create({"name": "Ordinaire (test)", "role_ids": [(6, 0, role.ids)]})

    def _compte(self, login):
        return (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create({"name": login, "login": login, "group_ids": [(6, 0, self.env.ref("base.group_user").ids)]})
        )

    def test_personne_ne_relie_son_propre_compte(self):
        # Garde de his_hr_base (sa propre fiche), verifiee ici avec les roles du poste.
        # Un officier sans fiche a lui (le coeur refuse deux fiches pour un meme compte).
        Employee = self.env["hr.employee"].with_user(self.rh2)
        with self.assertRaises(AccessError):
            Employee.create({"name": "Moi", "user_id": self.rh2.id, "job_id": self.ordinaire.id})
        autre = self.env["hr.employee"].create({"name": "Fiche sans compte", "job_id": self.ordinaire.id})
        with self.assertRaises(AccessError):
            autre.with_user(self.rh2).write({"user_id": self.rh2.id})
        self.assertFalse(self.rh2.has_group("his_access_base.group_annuaire"))

    def test_poste_reserve_attend_l_administrateur(self):
        """La RH donne le poste ; ses roles n'arrivent qu'une fois le titulaire confirme."""
        collegue = self.env["hr.employee"].create({"name": "Collegue", "user_id": self._compte("zz_aff_col").id})
        compte = collegue.user_id
        collegue.with_user(self.rh2).write({"job_id": self.direction.id})
        self.assertFalse(compte.has_group("his_access_base.group_annuaire"))
        self.assertEqual(compte.his_access_issue, "reserved_pending")
        # ni par la version, ni en reliant un compte a la fiche qui tient deja le poste
        fiche = self.env["hr.employee"].create({"name": "Directeur", "job_id": self.direction.id})
        fiche.with_user(self.rh2).write({"user_id": self._compte("zz_aff_dir").id})
        self.assertFalse(fiche.user_id.has_group("his_access_base.group_annuaire"))
        with self.assertRaises(AccessError):
            self.direction.with_user(self.rh2).action_appliquer_roles()
        self.direction.with_user(self.admin_droits).action_appliquer_roles()
        self.assertTrue(compte.has_group("his_access_base.group_annuaire"))
        self.assertFalse(compte.his_access_issue)
        # parti du poste, il ne le retrouve pas sans une nouvelle confirmation
        collegue.with_user(self.rh2).write({"job_id": self.ordinaire.id})
        collegue.with_user(self.rh2).write({"job_id": self.direction.id})
        self.assertFalse(compte.has_group("his_access_base.group_annuaire"))

    def test_poste_ordinaire_reste_a_la_rh(self):
        collegue = self.env["hr.employee"].create({"name": "Collegue 2", "user_id": self._compte("zz_aff_c2").id})
        collegue.with_user(self.rh2).write({"job_id": self.ordinaire.id})
        self.assertTrue(collegue.user_id.has_group("his_access_base.group_annuaire"))

    def test_le_compte_qui_quitte_le_poste_perd_ses_roles(self):
        compte = self._compte("zz_aff_dep")
        fiche = self.env["hr.employee"].create({"name": "Depart", "user_id": compte.id, "job_id": self.ordinaire.id})
        self.assertTrue(compte.has_group("his_access_base.group_annuaire"))
        fiche.action_archive()
        self.assertFalse(compte.has_group("his_access_base.group_annuaire"), "fiche archivee")
        fiche.action_unarchive()
        self.assertTrue(compte.has_group("his_access_base.group_annuaire"))
        fiche.write({"user_id": False})
        self.assertFalse(compte.has_group("his_access_base.group_annuaire"), "compte detache")
        fiche.write({"user_id": compte.id})
        fiche.version_id.write({"job_id": False})
        self.assertFalse(compte.has_group("his_access_base.group_annuaire"), "poste retire sur la version")
