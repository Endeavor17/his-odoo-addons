"""Le monde des tests de l'evaluation annuelle : celui de la mobilite (fige au
9 mars 2027), les titulaires des roles RH fixes, une campagne 2027."""

from datetime import date

from odoo.addons.his_hr_mobility.tests.common import HisMobilityCase

PERIOD = (date(2026, 1, 1), date(2026, 12, 31))
DEADLINES = (date(2027, 3, 20), date(2027, 3, 31), date(2027, 4, 10))


class HisEvaluationCase(HisMobilityCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write(
            {
                "his_hr_head_user_id": cls.head_user.id,
                "his_hr_admin_user_id": cls.admin_user.id,
                "his_hr_training_user_id": cls.training_user.id,
            }
        )
        cls.Campaign = cls.env["his.hr.evaluation.campaign"]
        cls.Evaluation = cls.env["his.hr.evaluation"]
        cls.test_criteria = cls.env["his.hr.evaluation.criterion"].create(
            [{"name": "Rigour (test)", "sequence": 1}, {"name": "Listening (test)", "sequence": 2}]
        )
        # La salariee du socle a un compte (sara) et une responsable (Mounia).
        cls.other_user = cls._his_user("Omar Autre", "omar.eval@his.test", "his_hr_leave.group_hr_employee")
        cls.other_emp = cls.env["hr.employee"].create(
            {"name": "Omar Autre", "user_id": cls.other_user.id, "parent_id": cls.receiving_emp.id}
        )

    @classmethod
    def _his_user(cls, name, login, *groups):
        return (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": name,
                    "login": login,
                    "email": login,
                    "group_ids": [(6, 0, [cls.env.ref(g).id for g in ("base.group_user", *groups)])],
                }
            )
        )

    def _campaign(self, year=2027, **kw):
        vals = {
            "year": year,
            "period_start": PERIOD[0].replace(year=year - 1),
            "period_end": PERIOD[1].replace(year=year - 1),
            "self_deadline": DEADLINES[0].replace(year=year),
            "manager_deadline": DEADLINES[1].replace(year=year),
            "hr_deadline": DEADLINES[2].replace(year=year),
        }
        vals.update(kw)
        return self.Campaign.sudo().create(vals)

    def _evaluation(self, state, employee=None, evaluator=None, campaign=None):
        """Une evaluation montee a la main dans l'etat voulu (tests d'acces)."""
        employee = employee or self.employee
        campaign = campaign or self.Campaign.sudo().search([("year", "=", 2027)], limit=1) or self._campaign()
        ev = self.Evaluation.sudo().create(
            {
                "campaign_id": campaign.id,
                "employee_id": employee.id,
                "evaluator_id": (evaluator or employee.parent_id.user_id or self.head_user).id,
                "line_ids": [(0, 0, {"name": c.name, "criterion_id": c.id, "sequence": c.sequence}) for c in self.test_criteria],
                "objective_ids": [(0, 0, {"kind": "review", "name": "Close the books"})],
            }
        )
        ev.private_id = self.env["his.hr.evaluation.private"].sudo().create({"evaluation_id": ev.id})
        ev.review_id = self.env["his.hr.evaluation.review"].sudo().create({"evaluation_id": ev.id})
        ev.state = state
        return ev

    def _as(self, record, user):
        self.env.invalidate_all()
        return record.with_user(user)

    def _start(self, employee=None):
        employee = employee or self.employee
        campaign = self.Campaign.sudo().search([("year", "=", 2027)]) or self._campaign()
        ev = self.Evaluation.sudo().search([("campaign_id", "=", campaign.id), ("employee_id", "=", employee.id)])
        if not ev:
            ev = self.Evaluation.sudo().create({"campaign_id": campaign.id, "employee_id": employee.id})
        campaign.state = "running"
        ev._his_start()
        return ev

    def _self_done(self, ev, user=None):
        user = user or self.employee_user
        mine = self._as(ev, user)
        for line in mine.line_ids:
            line.self_rating = "3"
        for obj in mine.objective_ids:
            obj.self_rating = "3"
        mine.action_submit_self()
        return ev

    def _manager_done(self, ev, recs=()):
        evaluator = ev.sudo().evaluator_id
        mgr = self._as(ev, evaluator)
        for line in mgr.line_ids:
            line.manager_rating = "3"
        for obj in mgr.objective_ids:
            obj.manager_rating = "3"
        mgr.write({"overall_rating": "3", "interview_date": date(2027, 3, 25)})
        Rec = self.env["his.hr.evaluation.recommendation"].with_user(evaluator)
        for kind, name in recs:
            vals = {"evaluation_id": ev.id, "kind": kind, "name": name}
            if kind == "training":
                vals["theme_id"] = self.theme.id
            Rec.create(vals)
        mgr.action_submit_manager()
        return ev

    def _hr_done(self, ev, status="kept"):
        talent = self._as(ev, self.talent_user)
        for rec in talent.recommendation_ids:
            rec.hr_status = status
        talent.review_id.opinion = "Fair evaluation."
        talent.action_send_validation()
        return ev

    def _acts(self, ev, user):
        return ev.sudo().activity_ids.filtered(lambda a: a.user_id == user)
