from psycopg2 import IntegrityError

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import DEADLINES, HisEvaluationCase


@tagged("post_install", "-at_install")
class TestEvaluationCampaign(HisEvaluationCase):
    def _new_emp(self, name, start=None, **vals):
        vals = {"name": name, "parent_id": self.manager_emp.id, **vals}
        if start:
            vals["contract_date_start"] = start
        return self.env["hr.employee"].create(vals)

    def _listed(self, campaign):
        return campaign.sudo().evaluation_ids.employee_id

    def test_prepare_eligibility(self):
        recent = self._new_emp("Recente", "2026-11-01")
        old = self._new_emp("Ancienne", "2026-09-01")
        trial = self._new_emp("En essai", "2026-01-15")
        trial.trial_date_end = "2027-04-30"
        gone = self._new_emp("Partie", "2025-01-01")
        gone.active = False
        campaign = self._campaign()
        campaign.with_user(self.talent_user).action_prepare()
        listed = self._listed(campaign)
        self.assertIn(old, listed)
        self.assertIn(self.employee, listed)
        self.assertNotIn(recent, listed)
        self.assertNotIn(trial, listed)
        self.assertNotIn(gone, listed)
        self.assertEqual(set(campaign.sudo().evaluation_ids.mapped("state")), {"draft"})

    def test_prepare_includes_unknown_seniority(self):
        unknown = self._new_emp("Sans date")
        campaign = self._campaign()
        campaign.with_user(self.talent_user).action_prepare()
        self.assertIn(unknown, self._listed(campaign))

    def test_prepare_twice_adds_missing_only(self):
        campaign = self._campaign()
        campaign.with_user(self.talent_user).action_prepare()
        count = len(campaign.sudo().evaluation_ids)
        campaign.sudo().evaluation_ids.filtered(lambda e: e.employee_id == self.other_emp).with_user(
            self.talent_user
        ).unlink()
        self._new_emp("Nouvelle", "2025-06-01")
        campaign.with_user(self.talent_user).action_prepare()
        # La personne retiree revient (preparer = completer la liste) ; la nouvelle s'ajoute.
        self.assertEqual(len(campaign.sudo().evaluation_ids), count + 1)

    def _launched(self, employees=None):
        campaign = self._campaign()
        campaign.with_user(self.talent_user).action_prepare()
        if employees is not None:
            campaign.sudo().evaluation_ids.filtered(lambda e: e.employee_id not in employees).unlink()
        campaign.with_user(self.talent_user).action_launch()
        return campaign

    def _ev(self, campaign, employee):
        return campaign.sudo().evaluation_ids.filtered(lambda e: e.employee_id == employee)

    def test_launch_with_account(self):
        campaign = self._launched(self.employee | self.manager_emp)
        self.assertEqual(campaign.state, "running")
        ev = self._ev(campaign, self.employee)
        self.assertEqual(ev.state, "self")
        self.assertEqual(ev.evaluator_id, self.manager_user)
        seeded = self.env["his.hr.evaluation.criterion"].search([("managers_only", "=", False)])
        self.assertEqual(len(ev.line_ids), len(seeded))
        self.assertTrue(ev.private_id)
        self.assertTrue(ev.review_id)
        act = ev.activity_ids.filtered(lambda a: a.user_id == self.employee_user)
        self.assertEqual(len(act), 1)
        self.assertEqual(act.date_deadline, DEADLINES[0])
        # La responsable encadre Sara : le critere « managers only » s'ajoute pour elle.
        mounia = self._ev(campaign, self.manager_emp)
        self.assertEqual(len(mounia.line_ids), len(seeded) + 1)

    def test_seeded_criteria(self):
        criteria = self.env["his.hr.evaluation.criterion"].search([]) - self.test_criteria
        self.assertEqual(len(criteria), 7)
        self.assertEqual(len(criteria.filtered("managers_only")), 1)

    def test_launch_without_account(self):
        campaign = self._launched(self.teacher)
        ev = self._ev(campaign, self.teacher)
        self.assertEqual(ev.state, "manager")
        self.assertTrue(ev.activity_ids.filtered(lambda a: a.user_id == self.manager_user))

    def test_evaluator_fallbacks(self):
        orphan = self._new_emp("Sans responsable", "2025-01-01", parent_id=False)
        head_emp = self.env["hr.employee"].search([("user_id", "=", self.head_user.id)])
        campaign = self._launched(orphan | head_emp | self.manager_emp)
        self.assertEqual(self._ev(campaign, orphan).evaluator_id, self.head_user)
        self.assertEqual(self._ev(campaign, head_emp).evaluator_id, self.director_user)
        # Mounia n'a pas de responsable : la Responsable RH l'evalue.
        self.assertEqual(self._ev(campaign, self.manager_emp).evaluator_id, self.head_user)

    def test_objectives_carried(self):
        last = self._campaign(year=2026)
        ev26 = self._evaluation("done", campaign=last)
        ev26.objective_ids.sudo().unlink()
        self.env["his.hr.evaluation.objective"].sudo().create(
            [
                {"evaluation_id": ev26.id, "kind": "next", "name": "Automate reports", "measure": "3 reports"},
                {"evaluation_id": ev26.id, "kind": "next", "name": "Train a colleague"},
            ]
        )
        campaign = self._launched(self.employee)
        review = self._ev(campaign, self.employee).objective_ids
        self.assertEqual(sorted(review.mapped("name")), ["Automate reports", "Train a colleague"])
        self.assertEqual(set(review.mapped("kind")), {"review"})
        self.assertIn("3 reports", review.mapped("measure"))

    @mute_logger("odoo.sql_db")
    def test_one_campaign_per_year(self):
        self._campaign()
        with self.assertRaises(IntegrityError):
            self._campaign()

    def test_close_refused_while_open(self):
        campaign = self._launched(self.employee)
        with self.assertRaises(UserError):
            campaign.with_user(self.talent_user).action_close()

    def test_close_ok_with_shared_left(self):
        campaign = self._launched(self.employee)
        self._ev(campaign, self.employee).state = "shared"
        campaign.with_user(self.talent_user).action_close()
        self.assertEqual(campaign.state, "closed")

    def test_counts_for_evaluator(self):
        campaign = self._launched(self.employee | self.other_emp)
        mine = self._as(campaign, self.manager_user)
        self.assertEqual(mine.count_self, 2)

    def test_start_added_by_hand(self):
        campaign = self._launched(self.employee)
        added = self.Evaluation.with_user(self.talent_user).create(
            {"campaign_id": campaign.id, "employee_id": self.other_emp.id}
        )
        self.assertEqual(added.state, "draft")
        added.with_user(self.talent_user).action_start()
        self.assertEqual(added.sudo().state, "self")
        self.assertEqual(added.sudo().evaluator_id, self.receiving_user)
