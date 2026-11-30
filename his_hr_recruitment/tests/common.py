"""Un poste du personnel de recette : grille, ligne de plan, fenetre de
demandes ouverte, la responsable d'equipe du socle comme demandeuse."""

from datetime import timedelta

from odoo import fields
from odoo.addons.his_hr_lifecycle.tests.common import HisHiringCase


class HisRecruitmentCase(HisHiringCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.today()
        company = cls.env.company
        company.write(
            {
                "his_hr_request_window_start": cls.today - timedelta(days=10),
                "his_hr_request_window_end": cls.today + timedelta(days=10),
                "his_hr_talent_user_id": cls.talent_user.id,
            }
        )
        cls.staff_job = cls.env["hr.job"].create({"name": "Purchasing Officer (recruitment test)"})
        cls.env["his.hr.headcount.plan"].create({"job_id": cls.staff_job.id, "planned": 3})
        cls.env["his.hr.salary.grid"].create({"job_id": cls.staff_job.id, "wage_min": 60000, "wage_max": 90000})

    def _request(self, user=None, **kw):
        vals = {
            "job_title": "Purchasing Officer",
            "job_id": self.staff_job.id,
            "reason": "plan",
            "logistics": "A desk and a laptop",
        }
        vals.update(kw)
        return self.env["his.hr.job.request"].with_user(user or self.manager_user).create(vals)

    def _approved_job(self):
        req = self._request()
        req.action_submit()
        req.with_user(self.head_user).action_check_plan()
        return req.job_id
