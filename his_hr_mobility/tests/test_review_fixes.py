"""Constats de la relecture finale de la PR 2 (I1-I3, M1-M5)."""

from datetime import date

from lxml import etree
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import freeze_time

from .common import HisMobilityCase


@tagged("post_install", "-at_install")
class TestReviewFixes(HisMobilityCase):
    def test_requester_cannot_retarget_the_employee(self):
        """I1 : la verification « soi-meme ou son equipe » ne se contourne pas par une ecriture."""
        head_emp = self.head_user.employee_ids[:1]
        draft = self._request(user=self.manager_user)
        with self.assertRaises(UserError):
            draft.with_user(self.manager_user).write({"employee_id": head_emp.id})
        mine = self._request()
        for vals in ({"state": "study"}, {"due_date": "2027-03-10"}, {"effective_date": "2027-04-01"}):
            with self.assertRaises(UserError):
                mine.with_user(self.employee_user).write(vals)
        # La societe suit le salarie, jamais l'appelant.
        other = self.env["res.company"].create({"name": "Autre (test)"})
        req = self._request(company_id=other.id)
        self.assertEqual(req.company_id, self.employee.company_id)
        # Le directeur lit tout, mais n'ecrit pas le brouillon d'un autre.
        self.director_user.group_ids = [(4, self.env.ref("his_hr_leave.group_hr_employee").id)]
        with self.assertRaises(AccessError):
            mine.with_user(self.director_user).write({"motivation": "Changed."})

    def test_talent_goes_on_without_missing_opinions(self):
        """I2 : un avis qui ne vient pas ne bloque pas la demande."""
        req = self._study()
        req.with_user(self.talent_user).action_ask_opinions()
        ops = req.sudo().opinion_ids
        ops.filtered(lambda o: o.role == "current").with_user(self.manager_user).action_give("favourable", "Ok.")
        with self.assertRaises(AccessError):
            req.with_user(self.manager_user).action_skip_opinions("Away.")
        with self.assertRaises(UserError):
            req.with_user(self.talent_user).action_skip_opinions(" ")
        wizard = (
            self.env["his.hr.mobility.wizard"]
            .with_user(self.talent_user)
            .create({"request_id": req.id, "mode": "skip", "reason": "Receiving manager on long leave."})
        )
        wizard.action_confirm()
        self.assertEqual(req.state, "proposal")
        skipped = ops.filtered(lambda o: o.role == "receiving")
        self.assertEqual((skipped.state, skipped.comment), ("skipped", "Receiving manager on long leave."))
        self.assertFalse(self._acts(req, self.receiving_user))

    def test_chatter_for_hr_only(self):
        """I3 : les notes internes ne s'affichent ni au salarie ni aux responsables."""
        Request = self.env["his.hr.mobility.request"]
        for user, shown in ((self.employee_user, False), (self.manager_user, False), (self.talent_user, True)):
            arch = Request.with_user(user).get_views([(False, "form")])["views"]["form"]["arch"]
            self.assertEqual(bool(etree.fromstring(arch).xpath("//chatter")), shown, user.name)

    def test_targets_frozen_once_opinions_asked(self):
        """M1 : le responsable d'accueil consulte est celui qui recoit le salarie."""
        req = self._study()
        talent = req.with_user(self.talent_user)
        talent.action_ask_opinions()
        with self.assertRaises(UserError):
            talent.write({"target_department_id": self.dept_a.id})

    def test_director_cannot_approve_past_effective_date(self):
        """M2 : pas d'avenant au lien deja mort ; Talent change la date d'abord."""
        req = self._director()
        with freeze_time("2027-04-01 09:00:00"):
            with self.assertRaises(UserError):
                req.with_user(self.director_user).action_approve()
            req.with_user(self.talent_user).action_change_date(date(2027, 4, 15))
            req.with_user(self.director_user).action_approve()
        self.assertEqual(req.sudo().ack_id.expires_on, date(2027, 4, 14))

    def test_manager_falls_back_to_parent_department(self):
        """M3 : sans responsable d'accueil, l'ancien responsable ne garde pas l'equipe."""
        head_emp = self.head_user.employee_ids[:1]
        top = self.env["hr.department"].create({"name": "Direction (test)", "manager_id": head_emp.id})
        self.dept_b.write({"parent_id": top.id, "manager_id": False})
        req = self._signed()
        with freeze_time("2027-04-01 05:00:00"):
            self.env["his.hr.mobility.request"]._cron_his_mobility()
        self.assertEqual(req.state, "done")
        self.assertEqual(self.employee.parent_id, head_emp)

    def test_later_version_blocks_apply_and_alerts_once(self):
        """M4 : une version deja datee apres le jour d'effet reprendrait l'ancien poste ; on n'applique pas."""
        req = self._signed(kind="promotion", target_job_id=self.target_job.id)
        self.employee.create_version({"date_version": date(2027, 5, 1)})
        for _day in range(2):
            with freeze_time("2027-04-01 05:00:00"):
                self.env["his.hr.mobility.request"]._cron_his_mobility()
        self.assertEqual(req.state, "signed")
        self.assertEqual(self.employee.job_id, self.staff_job)
        self.assertEqual(len(self._acts(req, self.talent_user)), 1)

    def test_suggestion_below_threshold_removed(self):
        """M5 : une suggestion tombee sous le seuil quitte la liste."""
        self.target_job.write({"his_staff": True, "no_of_recruitment": 1})
        self._give_skills(self.employee)
        self.target_job._his_refresh_suggestions()
        Suggestion = self.env["his.hr.mobility.suggestion"]
        self.assertTrue(Suggestion.search([("job_id", "=", self.target_job.id)]))
        self.env["ir.config_parameter"].sudo().set_param("his_hr.mobility_match_threshold", 90)
        self.target_job._his_refresh_suggestions()
        self.assertFalse(Suggestion.search([("job_id", "=", self.target_job.id)]))
