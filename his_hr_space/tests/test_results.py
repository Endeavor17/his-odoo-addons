from datetime import date, datetime, timedelta

from odoo import fields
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
        # Un mois ouvert plus recent n'a pas encore de resultat : la page garde le dernier mois clos.
        self.env["his.hr.qvp.campaign"].create(
            {
                "company_id": self.env.company.id,
                "month": date(2026, 11, 1),
                "close_date": date(2026, 11, 30),
                "opened_on": date(2026, 11, 1),
            }
        )
        # Formation de l'annee : une session tenue (1 present, cout 1000), une a venir cette annee,
        # une l'an prochain qui ne compte pas.
        today = fields.Date.context_today(self.env["his.hr.results"])
        training = self.env.ref("his_hr_training.event_type_training")
        Event = self.env["event.event"]

        def session(name, begin, state, cost=0):
            return Event.create(
                {
                    "name": name,
                    "event_type_id": training.id,
                    "date_begin": begin,
                    "date_end": begin + timedelta(hours=4),
                    "his_training_state": state,
                    "his_cost": cost,
                }
            )

        start = datetime(today.year, 1, 1, 9)
        held = session("Tenue", start + timedelta(days=1), "done", 1000)
        self.env["event.registration"].create(
            {"event_id": held.id, "name": "Present", "email": "p@example.com", "state": "done"}
        )
        session("A venir", max(datetime.now() + timedelta(hours=2), start), "ready")
        session("L'an prochain", datetime(today.year + 1, 1, 15, 9), "ready")
        Results = self.env["his.hr.results"].with_user(self.director_user)
        action = Results.action_his_open()
        results = Results.browse(action["res_id"])
        # Les equipes au resultat d'abord, la meilleure en tete ; celle sous le minimum a la fin.
        self.assertEqual(results.qvp_result_ids.ids, [green.id, red.id, small.id])
        self.assertEqual(results.qvp_hidden_count, 1)
        self.assertEqual(results.turnover_id, report)
        self.assertEqual(results.turnover_undated, 2)
        self.assertEqual(results.qvp_min, 5)
        self.assertEqual(results.qvp_month_label, "October 2026")
        self.assertEqual((results.training_done, results.training_attended, results.training_cost), (1, 1, 1000))
        self.assertEqual(
            results.training_upcoming, 1 if datetime.now() + timedelta(hours=2) < datetime(today.year + 1, 1, 1) else 0
        )
        self.assertTrue(results.action_his_open_turnover())
        # Talent ouvre la meme page.
        talent = self.env["his.hr.results"].with_user(self.talent_user)
        talent.browse(talent.action_his_open()["res_id"]).read(["qvp_result_ids", "turnover_rate", "training_done"])
