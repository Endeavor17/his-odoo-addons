"""Refonte RH etape 2 : « Dossiers RH » en six entrees. Chaque role atteint ses
ecrans par des parents visibles, et l'application ne deborde plus."""

from odoo.tests import tagged

from .common import HisSpaceCase


@tagged("post_install", "-at_install")
class TestMenusSixEntrees(HisSpaceCase):
    def _reachable(self, user):
        """Les feuilles que le client web affiche : un menu se voit si lui et
        tous ses parents sont visibles (_visible_menu_ids ignore les parents)."""
        self.env.invalidate_all()
        visible = self.env["ir.ui.menu"].with_user(user)._visible_menu_ids()
        root = self.env.ref("his_hr_dossier.menu_hr_files_root")
        Menu = self.env["ir.ui.menu"]
        leaves = Menu.search([("id", "child_of", root.id), ("action", "!=", False)])
        shown = leaves.filtered(lambda m: all(p.id in visible for p in Menu.search([("id", "parent_of", m.id)])))
        # Une feuille dont les PROPRES groupes visent l'utilisateur mais qu'un parent
        # cache : le defaut d'avant (demarches du salarie sous un parent RH). Les
        # feuilles sans groupe s'en remettent volontairement a leur section.
        mine = leaves.filtered(lambda m: m.id in visible and m.group_ids & user.all_group_ids)
        hidden = mine - shown
        entries = Menu.search([("parent_id", "=", root.id)]).filtered(lambda m: m.id in visible)
        return shown, hidden, entries

    def _xmlids(self, menus):
        return sorted(menus.mapped(lambda m: m.get_external_id().get(m.id) or m.complete_name))

    def test_aucune_feuille_cachee_par_un_parent(self):
        users = (
            self.employee_user,
            self.manager_user,
            self.talent_user,
            self.training_user,
            self.director_user,
            self.admin_user,
            self.payroll_user,
            self.attendance_user,
            self.head_user,
            self.it_user,
        )
        for user in users:
            _shown, hidden, entries = self._reachable(user)
            self.assertFalse(hidden, "%s: %s" % (user.name, self._xmlids(hidden)))
            self.assertLessEqual(len(entries), 7, "%s: %s" % (user.name, entries.mapped("name")))

    def test_la_tuile_reste_dans_dossiers_rh(self):
        """Le client web deduit l'application de l'ecran ouvert : un ecran partage avec une
        autre application y emmenait la RH (la tuile ouvrait l'application Employes)."""
        root = self.env.ref("his_hr_dossier.menu_hr_files_root")
        for user in (self.admin_user, self.talent_user, self.payroll_user, self.employee_user, self.manager_user):
            menus = self.env["ir.ui.menu"].with_user(user).load_web_menus(False)
            action = menus[root.id]["actionID"]
            self.assertTrue(action, user.name)
            apps = {menu["appID"] for menu in menus.values() if menu["actionID"] == action}
            self.assertEqual(apps, {root.id}, user.name)

    def test_le_salarie_ne_voit_que_ses_demarches(self):
        shown, _hidden, entries = self._reachable(self.employee_user)
        expected = [
            "his_hr_leave.menu_his_my_documents",
            "his_hr_mobility.menu_his_mobility_request",
            "his_hr_time.menu_his_my_anomalies",
            "his_hr_time.menu_his_my_overtime",
            "his_hr_training.menu_his_team_training",
            "his_hr_training.menu_his_training_need",
        ]
        # demarches ajoutees par his_hr_documents (module au-dessus de celui-ci), quand il est installe
        for xmlid in ("his_hr_documents.menu_his_my_missions", "his_hr_documents.menu_his_my_work_attestations"):
            if self.env.ref(xmlid, raise_if_not_found=False):
                expected.append(xmlid)
        self.assertEqual(self._xmlids(shown), sorted(expected))
        self.assertEqual(
            self._xmlids(entries),
            [
                "his_hr_dossier.menu_hr_files_employees",
                "his_hr_dossier.menu_hr_files_talents",
                "his_hr_dossier.menu_hr_files_time",
                "his_hr_training.menu_his_training_root",
            ],
        )
        # Plus d'anomalies sous Conges, ou personne ne les cherchait.
        anomalies = self.env.ref("his_hr_time.menu_his_my_anomalies")
        self.assertEqual(anomalies.parent_id, self.env.ref("his_hr_dossier.menu_hr_files_time"))

    def test_chaque_role_garde_ses_ecrans(self):
        expected = {
            self.manager_user: [
                "his_hr_qvp.menu_his_qvp_rate_team",
                "his_hr_mobility.menu_his_mobility_request",
                "his_hr_time.menu_his_hr_time_anomaly",
                "his_hr_lifecycle.menu_his_hr_contract_review",
            ],
            self.talent_user: [
                "his_hr_mobility.menu_his_mobility_suggestion",
                "his_hr_qvp.menu_his_talent_view",
                "his_hr_lifecycle.menu_his_hr_followup",
                "his_hr_recruitment.menu_his_staff_applicants",
            ],
            self.training_user: [
                "his_hr_training.menu_his_training_session",
                "his_hr_training.menu_his_training_need",
                "his_hr_lifecycle.menu_his_induction_cohort",
            ],
            self.director_user: [
                "his_hr_training.menu_his_training_plan",
                "his_hr_mobility.menu_his_mobility_request",
                "his_hr_qvp.menu_his_qvp_team_result",
                "his_hr_space.menu_his_hr_results",
            ],
            self.admin_user: [
                "his_hr_dossier.menu_his_hr_employee_list",
                "his_hr_dossier.menu_his_hr_document",
                "his_hr_leave.menu_his_hr_leave_register",
                "his_hr_leave.menu_his_hr_medical_visit",
                "his_hr_lifecycle.menu_his_hr_cnas_reduction",
                "his_hr_dossier.menu_his_hr_settings",
            ],
            self.payroll_user: ["his_hr_pay.menu_his_hr_pay_sheet", "his_hr_lifecycle.menu_his_hr_cnas_reduction"],
            self.attendance_user: ["his_hr_time.menu_his_hr_punch_import", "his_hr_pay.menu_his_hr_pay_sheet"],
        }
        for user, xmlids in expected.items():
            shown = self._xmlids(self._reachable(user)[0])
            for xmlid in xmlids:
                self.assertIn(xmlid, shown, "%s: %s" % (user.name, xmlid))
        # Le salarie ne voit ni les plans ni les sessions.
        shown = self._xmlids(self._reachable(self.employee_user)[0])
        self.assertNotIn("his_hr_training.menu_his_training_plan", shown)
