"""Relecture finale de la branche : chaque constat, un test vu rouge puis vert."""

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import HisEvaluationCase


@tagged("post_install", "-at_install")
class TestEvaluationReviewFixes(HisEvaluationCase):
    # C1 : le client web enregistre les lignes par la fiche parente (commandes one2many).
    def test_employee_saves_lines_through_the_form(self):
        ev = self._start()
        line = ev.line_ids[0]
        self._as(ev, self.employee_user).write(
            {"line_ids": [(1, line.id, {"self_rating": "3"})], "achievements": "Done"}
        )
        self.assertEqual(line.self_rating, "3")
        with self.assertRaises(AccessError):
            self._as(ev, self.employee_user).write({"line_ids": [(1, line.id, {"manager_rating": "4"})]})
        with self.assertRaises(AccessError):
            self._as(ev, self.employee_user).write({"line_ids": [(2, line.id)]})

    def test_evaluator_and_hr_save_through_the_form(self):
        ev = self._self_done(self._start())
        mgr = self._as(ev, self.manager_user)
        mgr.write(
            {
                "line_ids": [(1, line.id, {"manager_rating": "3"}) for line in ev.line_ids],
                "next_objective_ids": [(0, 0, {"name": "Automate reports"})],
                "recommendation_ids": [(0, 0, {"kind": "coaching", "name": "Public speaking"})],
                "overall_rating": "3",
            }
        )
        self.assertEqual(ev.next_objective_ids.kind, "next")
        rec = ev.recommendation_ids
        self.assertEqual(rec.name, "Public speaking")
        mgr.interview_date = "2027-03-25"
        mgr.action_submit_manager()
        self._as(ev, self.talent_user).write({"recommendation_review_ids": [(1, rec.id, {"hr_status": "kept"})]})
        self.assertEqual(rec.hr_status, "kept")
        with self.assertRaises(AccessError):
            self._as(ev, self.talent_user).write({"recommendation_review_ids": [(1, rec.id, {"name": "Other"})]})

    # I2 : la salariee ne suit pas sa fiche pendant les etapes qu'elle ne lit pas.
    def test_employee_not_follower_after_self(self):
        ev = self._self_done(self._start())
        self.assertNotIn(self.employee_user.partner_id, ev.message_partner_ids)
        self._hr_done(self._manager_done(ev))
        self._as(ev, self.head_user).action_validate()
        self.assertIn(self.employee_user.partner_id, ev.message_partner_ids)

    def test_old_evaluator_unsubscribed(self):
        ev = self._self_done(self._start())
        self.assertIn(self.manager_user.partner_id, ev.message_partner_ids)
        self._as(ev, self.talent_user).evaluator_id = self.receiving_user
        self.assertNotIn(self.manager_user.partner_id, ev.message_partner_ids)

    # I4 : la RH ajoute une personne a la main (hors liste preparee).
    def test_add_by_hand_wizard(self):
        campaign = self._campaign()
        campaign.with_user(self.talent_user).action_prepare()
        campaign.with_user(self.talent_user).action_launch()
        recent = self.env["hr.employee"].create(
            {"name": "Arrivee recente", "parent_id": self.manager_emp.id, "contract_date_start": "2026-12-01"}
        )
        wizard = (
            self.env["his.hr.evaluation.add"]
            .with_user(self.talent_user)
            .create({"campaign_id": campaign.id, "employee_ids": [(6, 0, recent.ids)]})
        )
        wizard.action_confirm()
        ev = campaign.sudo().evaluation_ids.filtered(lambda e: e.employee_id == recent)
        self.assertEqual(ev.state, "manager")
        with self.assertRaises(AccessError):
            self.env["his.hr.evaluation.add"].with_user(self.manager_user).create(
                {"campaign_id": campaign.id, "employee_ids": [(6, 0, recent.ids)]}
            ).action_confirm()

    # I5 : l'evaluateur n'est jamais vide, ni la personne evaluee.
    def test_evaluator_change_checked(self):
        ev = self._self_done(self._start())
        with self.assertRaises(ValidationError):
            self._as(ev, self.talent_user).evaluator_id = False
        with self.assertRaises(ValidationError):
            self._as(ev, self.talent_user).evaluator_id = self.employee_user

    # I6 : aucune tache ne va a la personne evaluee.
    def test_no_task_to_the_evaluated_head(self):
        self.env.company.his_hr_talent_user_id = self.head_user
        head_emp = self.env["hr.employee"].search([("user_id", "=", self.head_user.id)])
        ev = self._self_done(self._start(head_emp), self.head_user)
        self.Evaluation._cron_his_evaluation(today=ev.campaign_id.manager_deadline.replace(day=1).replace(month=4))
        self.assertFalse(self._acts(ev, self.head_user), "late task must not go to the evaluated head")
        self.assertTrue(self._acts(ev, self.director_user))
        self._manager_done(ev)
        self.assertFalse(self._acts(ev, self.head_user), "HR opinion task must not go to the evaluated head")

    def test_paper_task_not_to_the_evaluated_admin(self):
        admin_emp = self.env["hr.employee"].search([("user_id", "=", self.admin_user.id)])
        admin_emp.parent_id = self.manager_emp
        # Chaque compte a le libre-service salarie (le compte de test de l'administration RH ne l'a pas).
        self.admin_user.group_ids = [(4, self.env.ref("his_hr_leave.group_hr_employee").id)]
        ev = self._hr_done(self._manager_done(self._self_done(self._start(admin_emp), self.admin_user)))
        self._as(ev, self.head_user).action_validate()
        self.Evaluation._cron_his_evaluation(today=ev.validated_on.replace(month=ev.validated_on.month + 1))
        self.assertFalse(self._acts(ev, self.admin_user).filtered(lambda a: "paper" in (a.summary or "")))

    # I7 : les boutons verifient l'acces a la fiche (autre societe).
    def test_buttons_check_record_access(self):
        other_co = self.env["res.company"].create({"name": "Autre societe (eval)"})
        emp = self.env["hr.employee"].create({"name": "Ailleurs", "company_id": other_co.id})
        campaign = self._campaign(company_id=other_co.id)
        ev = self.Evaluation.sudo().create({"campaign_id": campaign.id, "employee_id": emp.id})
        with self.assertRaises(AccessError):
            ev.with_user(self.talent_user).action_cancel()
        with self.assertRaises(AccessError):
            ev.with_user(self.talent_user).action_start()

    # I8 : un evaluateur qui n'a que le libre-service salarie peut evaluer.
    def test_self_service_only_evaluator(self):
        boss_user = self._his_user("Bilal Chef", "bilal.eval@his.test", "his_hr_leave.group_hr_employee")
        boss = self.env["hr.employee"].create({"name": "Bilal Chef", "user_id": boss_user.id})
        self.other_emp.parent_id = boss
        ev = self._self_done(self._start(self.other_emp), self.other_user)
        mine = self._as(ev, boss_user)
        mine.private_id.read(["renewal"])
        mine.private_id.renewal = "renew"
        self.env["his.hr.evaluation.recommendation"].with_user(boss_user).create(
            {"evaluation_id": ev.id, "kind": "coaching", "name": "Delegation"}
        )
        self.env["his.hr.evaluation.objective"].with_user(boss_user).create(
            {"evaluation_id": ev.id, "kind": "next", "name": "Close the books"}
        )
        with self.assertRaises(UserError):
            mine.action_submit_manager()

    # Recette navigateur : apres l'envoi, la salariee ne lit plus la fiche ; le bouton
    # doit la ramener a sa liste, pas recharger une fiche qu'elle ne peut plus lire.
    def test_send_self_leaves_the_form(self):
        ev = self._start()
        mine = self._as(ev, self.employee_user)
        for line in mine.line_ids:
            line.self_rating = "3"
        result = mine.action_submit_self()
        self.assertIsInstance(result, dict)
        self.assertEqual(result.get("type"), "ir.actions.act_window")
        self.assertFalse(result.get("res_id"))
