"""Audit UX RH (2026-12-03), lot 1 : l'administration RH regle ses valeurs
sans etre administrateur, et une piece classee n'est jamais supprimee."""

from lxml import etree
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisHrCase, his_open_action


@tagged("post_install", "-at_install")
class TestReglagesRh(HisHrCase):
    def test_l_administration_rh_ouvre_et_enregistre_ses_reglages(self):
        self.assertFalse(self.admin_user._is_admin())
        result = his_open_action(self, self.admin_user, "his_hr_dossier.action_his_hr_settings", new=True)
        self.assertIn("his_hr_deadline_alert_days", result["views"]["form"]["arch"])
        icp = self.env["ir.config_parameter"].sudo()
        before_name = self.env.company.name
        settings = (
            self.env["res.config.settings"]
            .with_user(self.admin_user)
            .create(
                {
                    "his_hr_deadline_alert_days": 45,
                    "his_hr_head_user_id": self.head_user.id,
                    # Un reglage hors RH envoye quand meme : ignore.
                    "company_name": "Pirate",
                }
            )
        )
        settings.execute()
        self.assertEqual(icp.get_param("his_hr.deadline_alert_days"), "45")
        self.assertEqual(self.env.company.his_hr_head_user_id, self.head_user)
        self.assertEqual(self.env.company.name, before_name)

    def test_l_administration_rh_ne_touche_ni_ne_lit_le_reste(self):
        # Relecture finale : un default_* du contexte ecrivait la societe en super-utilisateur,
        # et la lecture rendait les cles d'API des autres reglages.
        footer = self.env.company.report_footer
        Settings = self.env["res.config.settings"].with_user(self.admin_user)
        Settings.with_context(default_report_footer="<p>Pirate</p>").create(
            {"his_hr_deadline_alert_days": 40}
        ).execute()
        self.assertEqual(self.env.company.report_footer, footer)
        defaults = Settings.default_get(["report_footer", "auth_totp_enforce", "his_hr_deadline_alert_days"])
        self.assertEqual(list(defaults), ["his_hr_deadline_alert_days"])
        settings = Settings.create({})
        with self.assertRaises(AccessError):
            settings.read(["report_footer"])
        self.assertTrue(settings.read(["his_hr_deadline_alert_days"]))

    def test_l_administration_rh_regle_sa_seule_societe(self):
        other = self.env["res.company"].create({"name": "Autre societe RH"})
        Settings = self.env["res.config.settings"].with_user(self.admin_user)
        with self.assertRaises(AccessError):
            Settings.with_context(allowed_company_ids=[other.id]).create(
                {"his_hr_admin_user_id": self.admin_user.id}
            ).execute()
        self.assertFalse(other.his_hr_admin_user_id)

    def test_un_salarie_sans_role_ne_regle_rien(self):
        with self.assertRaises(Exception):
            self.env["res.config.settings"].with_user(self.manager_user).create(
                {"his_hr_deadline_alert_days": 1}
            ).execute()


@tagged("post_install", "-at_install")
class TestPiecesJamaisSupprimees(HisHrCase):
    def test_une_piece_classee_ne_se_supprime_pas(self):
        doc_type = self.env["his.hr.document.type"].create({"name": "Avenant (ui)", "stage": "contract"})
        doc = self.env["his.hr.document"].create(
            {"employee_id": self.employee.id, "type_id": doc_type.id, "state": "accepted", "file_name": "a.pdf"}
        )
        with self.assertRaises(UserError):
            doc.with_user(self.admin_user).unlink()
        # Une piece attendue, jamais deposee, peut partir.
        missing = self.env["his.hr.document"].create(
            {"employee_id": self.teacher.id, "type_id": doc_type.id, "state": "missing"}
        )
        missing.with_user(self.admin_user).unlink()
        self.assertFalse(missing.exists())

    def test_pas_de_corbeille_dans_l_onglet_dossier(self):
        arch = self.env["hr.employee"].with_user(self.admin_user).get_views([(False, "form")])["views"]["form"]["arch"]
        node = etree.fromstring(arch).xpath("//field[@name='his_document_ids']/list")[0]
        self.assertEqual(node.get("delete"), "0")
