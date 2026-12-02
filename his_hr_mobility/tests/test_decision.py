from datetime import date, timedelta

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, tagged

from .common import EFFECTIVE, HisMobilityCase


@tagged("post_install", "-at_install")
class TestDecision(HisMobilityCase):
    def test_seniority_below_minimum_needs_reason(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.mobility_min_seniority_months", 24)
        req = self._study()
        with self.assertRaises(UserError):
            req.with_user(self.talent_user).action_ask_opinions()
        req.with_user(self.talent_user).seniority_override_reason = "Key skills, team short of staff."
        req.with_user(self.talent_user).action_ask_opinions()
        self.assertEqual(req.state, "opinions")

    def test_two_opinions_then_proposal(self):
        req = self._study()
        req.with_user(self.talent_user).action_ask_opinions()
        ops = req.sudo().opinion_ids
        self.assertEqual(set(ops.mapped("user_id").ids), {self.manager_user.id, self.receiving_user.id})
        self.assertTrue(self._acts(req, self.manager_user))
        ops.filtered(lambda o: o.role == "current").with_user(self.manager_user).action_give("favourable", "Ready.")
        self.assertEqual(req.state, "opinions")
        self.assertFalse(self._acts(req, self.manager_user))
        ops.filtered(lambda o: o.role == "receiving").with_user(self.receiving_user).action_give("unfavourable", "No.")
        self.assertEqual(req.state, "proposal")
        self.assertTrue(self._acts(req, self.talent_user))
        # Meme responsable des deux cotes : un seul avis.
        self.dept_b.manager_id = self.manager_emp
        other = self._study(employee_id=self.employee.id)
        other.with_user(self.talent_user).action_ask_opinions()
        self.assertEqual(len(other.sudo().opinion_ids), 1)

    def test_only_author_gives_opinion(self):
        req = self._study()
        req.with_user(self.talent_user).action_ask_opinions()
        current = req.sudo().opinion_ids.filtered(lambda o: o.role == "current")
        with self.assertRaises(AccessError):
            current.with_user(self.receiving_user).action_give("favourable", "Not mine.")
        with self.assertRaises(UserError):
            current.with_user(self.manager_user).action_give("favourable", "")
        with self.assertRaises(AccessError):
            current.with_user(self.manager_user).write({"opinion": "favourable"})

    def test_opinion_deadline_reminder_then_talent(self):
        req = self._study()
        req.with_user(self.talent_user).action_ask_opinions()
        due = req.sudo().opinion_ids[0].due_date
        self.assertEqual(due, date(2027, 3, 12))
        self._cron(due)
        self.assertEqual(len(self._acts(req, self.manager_user)), 2)
        self.assertFalse(self._acts(req, self.talent_user))
        self._cron(due + timedelta(days=1))
        self.assertEqual(len(self._acts(req, self.talent_user)), 2)
        self._cron(due + timedelta(days=2))
        self.assertEqual(len(self._acts(req, self.talent_user)), 2)

    def test_refusal_creates_development_action_and_notifies(self):
        req = self._study()
        with self.assertRaises(AccessError):
            req.with_user(self.employee_user).action_refuse("No.")
        wizard = (
            self.env["his.hr.mobility.wizard"]
            .with_user(self.talent_user)
            .create(
                {
                    "request_id": req.id,
                    "mode": "refuse",
                    "reason": "Two more years in the team first.",
                    "action_kind": "mentoring",
                    "action_name": "Mentoring by the receiving manager",
                }
            )
        )
        wizard.action_confirm()
        self.assertEqual(req.state, "refused")
        action = req.sudo().development_action_id
        self.assertEqual((action.origin, action.kind, action.owner_id), ("mobility", "mentoring", self.talent_user))
        msg = self.env["mail.message"].search(
            [
                ("model", "=", req._name),
                ("res_id", "=", req.id),
                ("partner_ids", "in", self.employee_user.partner_id.ids),
            ]
        )
        self.assertIn("Two more years", msg[:1].body)
        self.assertFalse(req.sudo().activity_ids)

    def test_propose_wage_outside_grid_needs_note(self):
        self.env["his.hr.salary.grid"].create({"job_id": self.target_job.id, "wage_min": 60000, "wage_max": 90000})
        req = self._proposal(kind="promotion", target_job_id=self.target_job.id)
        talent = req.with_user(self.talent_user)
        with self.assertRaises(UserError):
            talent.action_propose(EFFECTIVE, 100000)
        with self.assertRaises(UserError):
            talent.action_propose(date(2027, 3, 9), 80000)
        talent.action_propose(EFFECTIVE, 100000, 0, "Market rate for this profile.")
        self.assertEqual(req.state, "director")
        self.assertEqual(self._acts(req, self.director_user).date_deadline, date(2027, 4, 8))

    def test_director_approves_sends_amendment(self):
        req = self._director()
        with self.assertRaises(AccessError):
            req.with_user(self.talent_user).action_approve()
        req.with_user(self.director_user).action_approve()
        ack = req.sudo().ack_id
        self.assertEqual(req.state, "approved")
        self.assertEqual(ack.state, "pending")
        self.assertEqual(ack.expires_on, date(2027, 3, 31))
        self.assertEqual(req.decided_by_id, self.director_user)

    def test_director_refuses(self):
        req = self._director()
        req.with_user(self.director_user).action_refuse("Budget frozen.", {"kind": "other", "name": "Review in June"})
        self.assertEqual(req.state, "refused")
        self.assertEqual(req.decided_by_id, self.director_user)

    def test_director_deadline_reminder(self):
        req = self._director()
        self._cron(date(2027, 3, 31))
        self.assertEqual(len(self._acts(req, self.director_user)), 1)
        self._cron(date(2027, 4, 1))
        self.assertEqual(len(self._acts(req, self.director_user)), 2)
        self.assertFalse(self._acts(req, self.head_user))
        self._cron(date(2027, 4, 8))
        self.assertEqual(len(self._acts(req, self.head_user)), 1)

    def test_visibility(self):
        req = self._study()
        req.with_user(self.talent_user).action_ask_opinions()
        mine = req.with_user(self.employee_user)
        self.assertEqual(mine.state, "opinions")
        for field in ("opinion_ids", "proposed_wage", "seniority_months", "ack_id"):
            with self.assertRaises(AccessError):
                mine.read([field])
        outsider = self.env["res.users"].create(
            {
                "name": "Other Manager",
                "login": "other.manager@his.test",
                "group_ids": [(6, 0, [self.env.ref("his_hr_dossier.group_hr_team_manager").id])],
            }
        )
        self.assertFalse(self.env["his.hr.mobility.request"].with_user(outsider).search([("id", "=", req.id)]))
        # Cache vide : sinon on relit ce que le superutilisateur a charge, sans les regles.
        self.env.invalidate_all()
        asked = req.with_user(self.receiving_user)
        with self.assertRaises(AccessError):
            asked.read(["opinion_ids"])
        self.assertEqual(asked.his_my_opinion_ids.user_id, self.receiving_user)
        self.env.invalidate_all()
        Form(asked)
        director = self.env["his.hr.mobility.request"].with_user(self.director_user).browse(req.id)
        self.assertEqual(len(director.opinion_ids), 2)

    def test_manager_and_employee_open_form(self):
        with Form(self.env["his.hr.mobility.request"].with_user(self.employee_user)) as form:
            form.employee_id = self.employee
            form.kind = "transfer"
            form.target_department_id = self.dept_b
            form.motivation = "Closer to students."
        req = form.save()
        self.assertEqual((req.origin, req.target_manager_id), ("employee", self.receiving_emp))
        req.action_submit()
        req.with_user(self.talent_user).action_ask_opinions()
        Form(req.with_user(self.employee_user))
        Form(req.with_user(self.receiving_user))
        Form(req.with_user(self.director_user))
        self.assertTrue(req.with_user(self.receiving_user).his_my_opinion_pending)
        action = req.with_user(self.receiving_user).action_his_open_opinion()
        wizard = Form(self.env["his.hr.mobility.wizard"].with_user(self.receiving_user).with_context(action["context"]))
        wizard.opinion = "favourable"
        wizard.comment = "Welcome."
        wizard.save().action_confirm()
        self.assertEqual(req.sudo().opinion_ids.filtered(lambda o: o.role == "receiving").state, "given")
