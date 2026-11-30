from datetime import timedelta

from dateutil.relativedelta import relativedelta
from odoo.exceptions import AccessError

from .common import HisRecruitmentCase


class TestPipeline(HisRecruitmentCase):
    def _reason(self):
        return self.env["hr.applicant.refuse.reason"].search([], limit=1)

    def _acts(self, applicant, user):
        return applicant.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def test_staff_applicant_starts_in_review(self):
        app = self._apply()
        self.assertTrue(app.his_is_staff)
        self.assertEqual(app.his_state, "review")
        self.assertEqual(app.his_review_since, self.today)
        task = self._acts(app, self.manager_user)
        self.assertEqual(len(task), 1)
        self.assertEqual(task.date_deadline, self.today + timedelta(days=2))
        self.assertTrue(self._mails_to("nadia@cand.test"))

    def test_staff_applicant_never_triggers_campus(self):
        # Review Focus 1 : ni Campus+, ni le pont d'identite, ni le contact renomme
        partner = self.env["res.partner"].create({"name": "Nadia Originale", "email": "nadia@cand.test"})
        persons = self.env["his.person"].sudo().search_count([])
        Submission = self.env.get("campus.submission")
        submissions = Submission.sudo().search_count([]) if Submission is not None else 0
        app = self._apply(partner_name="Nadia Tapee")
        app.with_user(self.manager_user).action_his_keep()
        self.assertEqual(partner.name, "Nadia Originale")
        self.assertFalse(app.partner_id)
        self.assertEqual(self.env["his.person"].sudo().search_count([]), persons)
        if "campus_hiring_state" in app._fields:
            self.assertEqual(app.campus_hiring_state, "not_selected")
        if "his_person_id" in app._fields:
            self.assertFalse(app.his_person_id)
            self.assertFalse(app.his_person_candidate_id)
        if Submission is not None:
            self.assertEqual(Submission.sudo().search_count([]), submissions)

    def test_non_staff_applicant_untouched(self):
        job = self.env["hr.job"].create({"name": "Not a staff job"})
        app = self._apply(job=job, email_from="other@cand.test")
        self.assertFalse(app.his_state)
        self.assertTrue(app.partner_id)
        self.assertFalse(app.sudo().activity_ids)

    def test_keep_sends_booking_link(self):
        app = self._apply()
        app.with_user(self.manager_user).action_his_keep()
        self.assertEqual(app.his_state, "kept")
        self.assertFalse(self._acts(app, self.manager_user))
        self.assertTrue(app.sudo().his_token)
        self.assertTrue(app.his_token_expires_on)
        book = self._mails_to("nadia@cand.test").filtered(lambda m: app.sudo().his_token in (m.body_html or ""))
        self.assertEqual(len(book), 1)

    def test_reject_notifies_and_asks_pool_consent(self):
        app = self._apply()
        app.with_user(self.manager_user).action_his_reject(self._reason().id)
        self.assertEqual(app.his_state, "refused")
        self.assertFalse(app.active)
        self.assertEqual(app.application_status, "refused")
        self.assertFalse(self._acts(app, self.manager_user))
        refused = self._mails_to("nadia@cand.test").filtered(lambda m: "/his/hr/candidate/" in (m.body_html or ""))
        self.assertEqual(len(refused), 1)

    def test_reject_with_consent_sends_no_link(self):
        app = self._apply(his_pool_consent=True)
        app.with_user(self.manager_user).action_his_reject(self._reason().id)
        mails = self._mails_to("nadia@cand.test")
        self.assertFalse(mails.filtered(lambda m: "/his/hr/candidate/" in (m.body_html or "")))

    def test_review_reminder_and_escalation_once(self):
        app = self._apply()
        Applicant = self.env["hr.applicant"]
        reminders = lambda: self._mails_to(self.manager_user.email).filtered(  # noqa: E731
            lambda m: m.subject.startswith("Reminder: a CV")
        )
        Applicant._cron_cv_review(today=self.today + timedelta(days=1))
        self.assertFalse(reminders())
        Applicant._cron_cv_review(today=self.today + timedelta(days=2))
        self.assertEqual(len(reminders()), 1)
        self.assertFalse(self._acts(app, self.head_user))
        Applicant._cron_cv_review(today=self.today + timedelta(days=4))
        self.assertEqual(len(self._acts(app, self.head_user)), 1)
        Applicant._cron_cv_review(today=self.today + timedelta(days=5))
        self.assertEqual(len(reminders()), 1)
        self.assertEqual(len(self._acts(app, self.head_user)), 1)

    def test_internal_candidate_seniority(self):
        # Review Focus 5 : un salarie qui postule est repere et passe en premier
        emp = self.env["hr.employee"].create(
            {
                "name": "Ines Interne",
                "work_email": "ines@his.test",
                "contract_date_start": self.today - relativedelta(months=13),
                "contract_type_id": self.cdi.id,
            }
        )
        app = self._apply(partner_name="Ines Interne", email_from="INES@his.test")
        self.assertEqual(app.sudo().his_employee_id, emp)
        self.assertTrue(app.his_internal)
        self.assertGreaterEqual(app.his_seniority_months, 12)
        self.assertTrue(app.his_seniority_ok)
        outsider = self._apply(email_from="out@cand.test")
        self.assertFalse(outsider.his_internal)
        # « en premier » : default_order des vues du recrutement, pas _order (Campus+ garde le sien)
        kanban = self.env.ref("his_hr_recruitment.hr_applicant_view_kanban_his_staff")
        self.assertIn("his_internal desc", kanban.arch)

    def test_last_candidate_refused_tells_talent(self):
        app = self._apply()
        app.with_user(self.manager_user).action_his_reject(self._reason().id)
        self.assertEqual(len(self._acts(app, self.talent_user)), 1)

    def test_other_candidate_left_no_talent_task(self):
        first = self._apply()
        second = self._apply(email_from="second@cand.test")
        second.with_user(self.manager_user).action_his_keep()
        first.with_user(self.manager_user).action_his_reject(self._reason().id)
        self.assertFalse(self._acts(first, self.talent_user))

    def test_stranger_manager_cannot_keep(self):
        stranger = self.env["res.users"].create(
            {
                "name": "Sofiane Stranger",
                "login": "stranger.hr@his.test",
                "group_ids": [(6, 0, [self.env.ref("his_hr_dossier.group_hr_team_manager").id])],
            }
        )
        app = self._apply()
        with self.assertRaises(AccessError):
            app.with_user(stranger).action_his_keep()
