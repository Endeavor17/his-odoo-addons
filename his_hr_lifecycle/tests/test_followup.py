from datetime import timedelta

from dateutil.relativedelta import relativedelta
from odoo.exceptions import AccessError

from .common import HisHiringCase


class TestFollowup(HisHiringCase):
    def _signed_since(self, months_ago=0, days=0, **kw):
        start = self.today - relativedelta(months=months_ago) - timedelta(days=days)
        return self._sign(
            self._hiring(
                start_date=start,
                trial_end_date=start + timedelta(days=90),
                contract_end_date=start + timedelta(days=365),
                **kw,
            )
        )

    def _follows(self, hiring):
        return self.env["his.hr.followup"].sudo().search([("hiring_id", "=", hiring.id)])

    def test_one_month_sends_both(self):
        hiring = self._signed_since(months_ago=1)
        self.env["his.hr.hiring"]._cron_followups(today=self.today)
        follows = self._follows(hiring)
        self.assertEqual(sorted(follows.mapped("respondent")), ["manager", "recruit"])
        self.assertEqual(set(follows.mapped("months")), {1})
        self.assertEqual(len(follows.survey_input_id), 2)
        manager = follows.filtered(lambda f: f.respondent == "manager")
        self.assertEqual(manager.survey_input_id.partner_id, self.manager_user.partner_id)
        mail = self.env["mail.mail"].search([("model", "=", "his.hr.followup"), ("res_id", "in", follows.ids)])
        self.assertEqual(len(mail), 1)
        # le lien va sur la tache du suivi, pas sur les autres taches de la responsable
        acts = hiring.sudo().activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        linked = acts.filtered(lambda a: "survey" in (a.note or ""))
        self.assertEqual(len(linked), 1)
        self.assertIn("follow-up", linked.summary)

    def test_not_yet_due(self):
        hiring = self._signed_since(months_ago=0, days=10)
        self.env["his.hr.hiring"]._cron_followups(today=self.today)
        self.assertFalse(self._follows(hiring))

    def test_rerun_sends_nothing_new(self):
        hiring = self._signed_since(months_ago=1)
        Hiring = self.env["his.hr.hiring"]
        Hiring._cron_followups(today=self.today)
        Hiring._cron_followups(today=self.today)
        self.assertEqual(len(self._follows(hiring)), 2)

    def test_late_start_catches_up_once(self):
        hiring = self._signed_since(months_ago=4)
        self.env["his.hr.hiring"]._cron_followups(today=self.today)
        self.assertEqual(set(self._follows(hiring).mapped("months")), {1, 3})
        self.assertEqual(len(self._follows(hiring)), 4)

    def test_manager_missing_goes_to_head(self):
        hiring = self._signed_since(months_ago=1, manager_id=False)
        self.env["his.hr.hiring"]._cron_followups(today=self.today)
        manager = self._follows(hiring).filtered(lambda f: f.respondent == "manager")
        self.assertEqual(manager.survey_input_id.partner_id, self.head_user.partner_id)

    def test_talent_reads_answers_officer_does_not(self):
        hiring = self._signed_since(months_ago=1)
        self.env["his.hr.hiring"]._cron_followups(today=self.today)
        follow = self._follows(hiring)[:1]
        Users = self.env["res.users"].with_context(no_reset_password=True)
        talent = Users.create(
            {
                "name": "Tina Talent",
                "login": "talent.follow@his.test",
                "group_ids": [(6, 0, [self.env.ref("his_hr_dossier.group_hr_talent").id])],
            }
        )
        officer = Users.create(
            {
                "name": "Olivia Officer",
                "login": "officer.follow@his.test",
                "group_ids": [(6, 0, [self.env.ref("hr.group_hr_user").id])],
            }
        )
        self.assertTrue(follow.with_user(talent).survey_input_id.with_user(talent).read(["state"]))
        with self.assertRaises(AccessError):
            follow.with_user(officer).read(["months"])

    def test_departed_employee_gets_none(self):
        hiring = self._signed_since(months_ago=1)
        hiring.sudo().employee_id.active = False
        self.env["his.hr.hiring"]._cron_followups(today=self.today)
        self.assertFalse(self._follows(hiring))
