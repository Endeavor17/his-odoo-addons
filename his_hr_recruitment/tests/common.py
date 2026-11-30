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

    def setUp(self):
        super().setUp()
        self.job_open = self._published_job()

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

    def _published_job(self):
        job = self._approved_job()
        job.sudo().write({"his_pool_checked": True, "his_published": True})
        return job

    def _apply(self, job=None, **kw):
        vals = {
            "partner_name": "Nadia Candidate",
            "email_from": "nadia@cand.test",
            "partner_phone": "0661 00 00 01",
            "job_id": (job or self.job_open).id,
        }
        vals.update(kw)
        return self.env["hr.applicant"].sudo().create(vals)

    def _mails_to(self, email):
        return self.env["mail.mail"].search([("email_to", "ilike", email)])

    def _kept(self, **kw):
        app = self._apply(**kw)
        app.with_user(self.manager_user).action_his_keep()
        return app

    def _booked(self, start=None, **kw):
        from odoo import fields as f

        app = self._kept(**kw)
        taken = self.env["his.hr.interview.slot"].sudo().search_count([])
        start = start or f.Datetime.now().replace(microsecond=0) + timedelta(days=2, hours=taken)
        slot = (
            self.env["his.hr.interview.slot"]
            .with_user(self.manager_user)
            .create({"job_id": app.job_id.id, "start": start, "interviewer_ids": [(6, 0, [self.manager_user.id])]})
        )
        assert slot._his_book(app)
        return app, slot

    def _finish(self, user_input):
        user_input.sudo().write({"state": "done"})

    def _evaluated(self, **kw):
        """Entretien passe, les deux grilles remplies, les deux avis favorables."""
        app, _slot = self._booked(**kw)
        self._finish(app.sudo().his_talent_input_id)
        self._finish(app.sudo().his_manager_input_id)
        app.with_user(self.talent_user).action_his_verdict("approve")
        app.with_user(self.manager_user).action_his_verdict("approve")
        return app

    def _terms(self, app, salary=80000, **kw):
        vals = {
            "his_salary": salary,
            "his_contract_type_id": self.cdi.id,
            "his_start_date": self.today + timedelta(days=30),
            "his_calendar_id": self.env.company.resource_calendar_id.id,
        }
        vals.update(kw)
        app.sudo().write(vals)
        return app

    def _validated(self, **kw):
        app = self._terms(self._evaluated(**kw))
        app.with_user(self.talent_user).action_his_submit_salary()
        app.with_user(self.head_user).action_his_validate()
        return app

    def _offered(self, **kw):
        app = self._validated(**kw)
        app.with_user(self.talent_user).action_his_send_offer()
        return app
