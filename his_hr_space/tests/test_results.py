from datetime import date

from odoo.tests import tagged

from .common import HisSpaceCase


@tagged("post_install", "-at_install")
class TestResultatsDirecteur(HisSpaceCase):
    def test_le_directeur_lit_ses_resultats(self):
        campaign = self.env["his.hr.qvp.campaign"].create(
            {
                "company_id": self.env.company.id,
                "month": date(2026, 10, 1),
                "close_date": date(2026, 10, 31),
                "opened_on": date(2026, 10, 1),
                "state": "closed",
            }
        )
        Team = self.env["his.hr.qvp.team.result"]
        dept, dept2, dept3 = self.env["hr.department"].create([{"name": "Equipe %s (resultats)" % i} for i in range(3)])
        small = Team.create({"campaign_id": campaign.id, "department_id": dept.id, "invited": 4, "respondents": 3})
        red = Team.create(
            {
                "campaign_id": campaign.id,
                "department_id": dept2.id,
                "invited": 9,
                "respondents": 8,
                "enough": True,
                "score": 30,
                "colour": "red",
            }
        )
        green = Team.create(
            {
                "campaign_id": campaign.id,
                "department_id": dept3.id,
                "invited": 9,
                "respondents": 9,
                "enough": True,
                "score": 80,
                "colour": "green",
            }
        )
        report = self.env["his.hr.turnover.report"].create(
            {
                "company_id": self.env.company.id,
                "year": 2026,
                "quarter": 3,
                "date_end": date(2026, 9, 30),
                "undated_count": 2,
            }
        )
        Results = self.env["his.hr.results"].with_user(self.director_user)
        action = Results.action_his_open()
        results = Results.browse(action["res_id"])
        # Les equipes au resultat d'abord, la meilleure en tete ; celle sous le minimum a la fin.
        self.assertEqual(results.qvp_result_ids.ids, [green.id, red.id, small.id])
        self.assertEqual(results.qvp_hidden_count, 1)
        self.assertEqual(results.turnover_id, report)
        self.assertEqual(results.turnover_undated, 2)
        self.assertEqual(results.qvp_min, 5)
        results.read(["training_done", "training_attended", "training_cost", "qvp_month_label"])
        self.assertTrue(results.action_his_open_turnover())
