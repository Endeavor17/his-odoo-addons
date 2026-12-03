"""Audit UX RH (2026-12-03), lot 1 : chaque role atteint ses ecrans par les
menus, et un responsable ne voit d'une mobilite que le resume et son avis."""

from odoo.addons.his_hr_dossier.tests.common import his_open_action
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools.safe_eval import safe_eval

from .common import HisMobilityCase


@tagged("post_install", "-at_install")
class TestMenusParRole(HisMobilityCase):
    def _visible(self, user):
        self.env.invalidate_all()
        return self.env["ir.ui.menu"].with_user(user)._visible_menu_ids()

    def test_le_salarie_atteint_formation_mobilite_et_ses_pieces(self):
        visible = self._visible(self.employee_user)
        for xmlid in (
            "his_hr_dossier.menu_hr_files_root",
            "his_hr_leave.menu_his_my_documents",
            "his_hr_training.menu_his_training_my_needs",
            "his_hr_training.menu_his_team_training",
            "his_hr_mobility.menu_his_my_mobility",
        ):
            self.assertIn(self.env.ref(xmlid).id, visible, xmlid)
        # Rien d'autre que ses propres demarches dans l'application.
        root = self.env.ref("his_hr_dossier.menu_hr_files_root")
        children = self.env["ir.ui.menu"].search([("id", "child_of", root.id), ("id", "!=", root.id)])
        # Le client web construit l'arbre depuis la racine : un menu se voit si
        # lui et tous ses parents sont visibles.
        reachable = children.filtered(
            lambda m: all(p.id in visible for p in m._origin.search([("id", "parent_of", m.id)]))
        )
        seen = reachable.mapped(lambda m: m.get_external_id()[m.id])
        self.assertEqual(
            sorted(seen),
            sorted(
                [
                    "his_hr_leave.menu_his_my_documents",
                    "his_hr_training.menu_his_training_my_needs",
                    "his_hr_training.menu_his_team_training",
                    "his_hr_mobility.menu_his_my_mobility",
                ]
            ),
        )

    def test_chaque_role_garde_ses_menus(self):
        expected = {
            self.manager_user: ["his_hr_qvp.menu_his_qvp_rate_team", "his_hr_mobility.menu_his_my_mobility"],
            self.director_user: ["his_hr_training.menu_his_training_session", "his_hr_mobility.menu_his_mobility_root"],
            self.talent_user: ["his_hr_mobility.menu_his_mobility_suggestion", "his_hr_qvp.menu_his_talent_view"],
            self.training_user: ["his_hr_training.menu_his_training_session"],
            self.admin_user: ["his_hr_dossier.menu_his_hr_document", "his_hr_dossier.menu_his_hr_settings"],
        }
        for user, xmlids in expected.items():
            visible = self._visible(user)
            for xmlid in xmlids:
                self.assertIn(self.env.ref(xmlid).id, visible, "%s: %s" % (user.name, xmlid))

    def test_mes_pieces_ne_montrent_que_les_siennes(self):
        Type = self.env["his.hr.document.type"]
        Doc = self.env["his.hr.document"]
        payslip = Type.create({"name": "Payslip (ui)", "stage": "contract", "employee_visible": True, "multiple": True})
        hidden = Type.create({"name": "HR note (ui)", "stage": "contract", "employee_visible": False})
        mine = Doc.create({"employee_id": self.employee.id, "type_id": payslip.id, "state": "accepted"})
        Doc.create({"employee_id": self.employee.id, "type_id": hidden.id, "state": "accepted"})
        Doc.create({"employee_id": self.manager_emp.id, "type_id": payslip.id, "state": "accepted"})
        his_open_action(self, self.employee_user, "his_hr_leave.action_his_my_documents")
        self.env.invalidate_all()
        action = self.env.ref("his_hr_leave.action_his_my_documents")
        found = Doc.with_user(self.employee_user).search(safe_eval(action.domain, {"uid": self.employee_user.id}))
        self.assertEqual(found, mine)
        # Le lien du courriel du bulletin ouvre la piece dans cette application.
        best = (
            self.env["ir.ui.menu"]
            .with_user(self.employee_user)
            ._get_best_backend_root_menu_id_for_model("his.hr.document")
        )
        self.assertEqual(best, self.env.ref("his_hr_dossier.menu_hr_files_root").id)


@tagged("post_install", "-at_install")
class TestEtudeMobilite(HisMobilityCase):
    def test_le_responsable_ne_voit_pas_l_etude(self):
        req = self._study()
        req.with_user(self.talent_user).action_ask_opinions()
        result = his_open_action(self, self.manager_user, "his_hr_mobility.action_his_hr_mobility_request")
        arch = result["views"]["form"]["arch"]
        self.assertNotIn('name="study"', arch)
        self.assertNotIn("seniority_months", arch)
        self.assertNotIn("matching_score", arch)
        self.assertIn('name="my_opinion"', arch)
        # Talent la voit toujours.
        arch = his_open_action(self, self.talent_user, "his_hr_mobility.action_his_hr_mobility_request")["views"][
            "form"
        ]["arch"]
        self.assertIn('name="study"', arch)

    def test_anciennete_inconnue_sans_date_de_contrat(self):
        self.employee.sudo().contract_date_start = False
        req = self._study().with_user(self.talent_user)
        self.assertFalse(req.seniority_known)
        with self.assertRaisesRegex(UserError, "unknown"):
            req.action_ask_opinions()
        self.employee.sudo().contract_date_start = "2020-01-01"
        req.invalidate_recordset()
        self.assertTrue(req.seniority_known)
