import re
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged

from .common import HisRecruitmentCase


class TestOffer(HisRecruitmentCase):
    def _acts(self, record, user):
        return record.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def test_salary_in_grid_goes_to_head(self):
        app = self._terms(self._evaluated())
        app.with_user(self.talent_user).action_his_submit_salary()
        self.assertTrue(app.sudo().his_salary_in_grid)
        self.assertEqual(app.his_state, "validation")
        self.assertEqual(len(self._acts(app, self.head_user)), 1)
        with self.assertRaises(AccessError):
            app.with_user(self.director_user).action_his_validate()

    def test_salary_outside_or_no_grid_goes_to_director(self):
        app = self._terms(self._evaluated(), salary=150000)
        app.with_user(self.talent_user).action_his_submit_salary()
        self.assertEqual(app.his_state, "exception")
        self.assertEqual(len(self._acts(app, self.director_user)), 1)
        app.with_user(self.director_user).action_his_validate()
        self.assertEqual(app.his_state, "validated")
        self.env["his.hr.salary.grid"].search([]).unlink()
        other = self._terms(self._evaluated(email_from="other@cand.test", partner_name="Omar Other"))
        other.with_user(self.talent_user).action_his_submit_salary()
        self.assertEqual(other.his_state, "exception")

    def test_submit_needs_terms(self):
        app = self._evaluated()
        with self.assertRaises(UserError):
            app.with_user(self.talent_user).action_his_submit_salary()

    def test_director_reads_only_exceptions(self):
        exception = self._terms(self._evaluated(), salary=150000)
        exception.with_user(self.talent_user).action_his_submit_salary()
        normal = self._terms(self._evaluated(email_from="normal@cand.test", partner_name="Nour Normal"))
        normal.with_user(self.talent_user).action_his_submit_salary()
        visible = self.env["hr.applicant"].with_user(self.director_user).search([])
        self.assertIn(exception, visible)
        self.assertNotIn(normal, visible)
        self.assertEqual(exception.with_user(self.director_user).his_salary, 150000)

    def test_validation_matches_existing_person(self):
        person = (
            self.env["his.person"]
            .sudo()
            .create({"name": "Nadia Candidate", "email_personnel": "nadia@cand.test", "type_personne": "etudiant"})
        )
        app = self._terms(self._evaluated())
        app.with_user(self.talent_user).action_his_submit_salary()
        app.with_user(self.head_user).action_his_validate()
        self.assertEqual(app.his_state, "validation")
        self.assertEqual(app.sudo().his_staff_suggested_person_id, person)
        app.with_user(self.head_user).action_his_use_suggested_person()
        app.with_user(self.head_user).action_his_validate()
        self.assertEqual(app.his_state, "validated")
        self.assertEqual(app.sudo().his_staff_person_id, person)

    def test_validation_creates_candidate_person(self):
        app = self._validated()
        person = app.sudo().his_staff_person_id
        self.assertEqual(person.type_personne, "candidat")
        self.assertFalse(person.matricule_institutionnel)
        self.assertEqual(person.email_personnel, "nadia@cand.test")

    def test_internal_employee_goes_to_mobility(self):
        # Review Focus 5 : un salarie retenu change de poste, il n'est pas embauche une seconde fois
        emp = self.env["hr.employee"].create({"name": "Ines Interne", "work_email": "ines@his.test"})
        app = self._validated(partner_name="Ines Interne", email_from="ines@his.test")
        self.assertEqual(app.his_state, "mobility")
        self.assertEqual(app.sudo().his_staff_person_id, emp.person_id)
        # relecture I5 : la tache est sur la fiche salarie, que l'Administration RH ouvre
        self.assertEqual(len(self._acts(emp, self.admin_user)), 1)
        with self.assertRaises(UserError):
            app.with_user(self.talent_user).action_his_send_offer()

    def test_offer_accept_starts_hiring(self):
        app = self._offered()
        self.assertEqual(app.his_state, "offer")
        offer_mail = self._mails_to("nadia@cand.test").filtered(lambda m: "offer" in (m.subject or "").lower())
        self.assertEqual(len(offer_mail), 1)
        self.assertTrue(offer_mail.attachment_ids)
        # L'offre porte le salaire : ni le courriel ni le PDF ne passent par l'historique de la candidature.
        self.assertFalse(offer_mail.model)
        self.assertFalse(app.sudo().message_ids.attachment_ids)
        request = self.job_open.sudo().his_request_id
        self.assertTrue(app.sudo()._his_answer_offer("accept", "", "10.0.0.7"))
        self.assertEqual(app.his_state, "accepted")
        hiring = app.sudo().his_hiring_id
        self.assertEqual(hiring.state, "collecting")
        self.assertEqual(hiring.person_id, app.sudo().his_staff_person_id)
        self.assertEqual(hiring.applicant_id, app)
        self.assertEqual(hiring.job_id, self.job_open)
        self.assertEqual(hiring.manager_id, self.manager_emp)
        self.assertEqual(hiring.sudo().wage, 80000)
        self.assertEqual(hiring.start_date, app.his_start_date)
        self.assertEqual(request.hired_count, 1)
        self.assertEqual(len(self._acts(app, self.manager_user).filtered(lambda a: "arrives" in a.summary)), 1)
        self.assertEqual(len(self._acts(app, self.training_user)), 1)

    def test_offer_decline_refuses_and_loops(self):
        app = self._offered()
        self.assertTrue(app.sudo()._his_answer_offer("decline", "Better offer elsewhere", "10.0.0.7"))
        self.assertEqual(app.his_state, "declined")
        self.assertEqual(app.refuse_reason_id, self.env.ref("his_hr_recruitment.refuse_reason_declined_offer"))
        self.assertFalse(app.sudo().his_hiring_id)
        self.assertEqual(len(self._acts(app, self.talent_user)), 1)
        self.assertFalse(app.sudo()._his_answer_offer("accept", "", "10.0.0.7"))

    def test_acceptance_hiring_failure_kept(self):
        # Review Focus 3 : la personne est devenue salariee entre-temps
        app = self._offered()
        person = app.sudo().his_staff_person_id
        self.env["hr.employee"].create({"name": "Nadia Candidate", "person_id": person.id})
        self.assertTrue(app.sudo()._his_answer_offer("accept", "", "10.0.0.7"))
        self.assertEqual(app.his_state, "accepted")
        self.assertFalse(app.sudo().his_hiring_id)
        self.assertTrue(app.sudo().his_hiring_error)
        self.assertEqual(len(self._acts(self.job_open, self.admin_user)), 1)

    def test_offer_reminder_and_expiry_once(self):
        app = self._offered()
        Applicant = self.env["hr.applicant"]
        reminders = lambda: self._mails_to("nadia@cand.test").filtered(  # noqa: E731
            lambda m: (m.subject or "").startswith("Reminder")
        )
        Applicant._cron_offers_and_retention(today=self.today + timedelta(days=2))
        self.assertFalse(reminders())
        Applicant._cron_offers_and_retention(today=self.today + timedelta(days=3))
        Applicant._cron_offers_and_retention(today=self.today + timedelta(days=4))
        self.assertEqual(len(reminders()), 1)
        Applicant._cron_offers_and_retention(today=self.today + timedelta(days=31))
        Applicant._cron_offers_and_retention(today=self.today + timedelta(days=32))
        self.assertEqual(len(self._acts(app, self.talent_user)), 1)

    def test_retention_listing(self):
        reason = self.env.ref("his_hr_recruitment.refuse_reason_not_fit")
        old = self._apply(email_from="old@cand.test")
        old.sudo()._his_refuse(reason)
        kept = self._apply(email_from="kept@cand.test", his_pool_consent=True)
        kept.sudo()._his_refuse(reason)
        (old | kept).sudo().write({"refuse_date": fields.Datetime.now() - relativedelta(months=7)})
        talent_before = len(self._acts(old, self.talent_user))
        self.env["hr.applicant"]._cron_offers_and_retention(today=self.today)
        self.env["hr.applicant"]._cron_offers_and_retention(today=self.today)
        self.assertEqual(len(self._acts(old, self.talent_user)), talent_before + 1)
        self.assertFalse(self._acts(kept, self.talent_user).filtered(lambda a: "Retention" in a.summary))

    def test_signature_links_applicant_employee(self):
        app = self._offered()
        app.sudo()._his_answer_offer("accept", "", "10.0.0.7")
        hiring = app.sudo().his_hiring_id
        self._sign(hiring)
        self.assertEqual(app.sudo().employee_id, hiring.sudo().employee_id)


@tagged("post_install", "-at_install")
class TestOfferPage(HttpCase, HisRecruitmentCase):
    def test_offer_page_accept_http(self):
        app = self._terms(self._evaluated())
        app.with_user(self.talent_user).action_his_submit_salary()
        app.with_user(self.head_user).action_his_validate()
        app.with_user(self.talent_user).action_his_send_offer()
        url = "/his/hr/candidate/%s" % app.sudo().his_token
        page = self.url_open(url)
        self.assertIn("Accept", page.text)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        done = self.url_open(url + "/offer", data={"csrf_token": csrf, "answer": "accept"})
        self.assertEqual(done.status_code, 200)
        self.assertIn("Welcome", done.text)
        self.assertEqual(app.his_state, "accepted")

    def test_pool_consent_page(self):
        app = self._apply()
        app.with_user(self.manager_user).action_his_reject(self.env.ref("his_hr_recruitment.refuse_reason_not_fit").id)
        url = "/his/hr/candidate/%s" % app.sudo().his_token
        page = self.url_open(url)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        self.url_open(url + "/pool", data={"csrf_token": csrf, "answer": "yes"})
        self.assertTrue(app.his_pool_consent)
        self.assertIn("Nothing more to do", self.url_open(url).text)


class TestFormsByRole(HisRecruitmentCase):
    """Recette 2026-11-30 : un champ a groupes cite dans un invisible= fait
    planter le formulaire entier pour qui n'a pas le groupe."""

    def test_applicant_form_opens_for_each_role(self):
        from odoo.tests import Form

        app = self._terms(self._evaluated(), salary=150000)
        app.with_user(self.talent_user).action_his_submit_salary()
        view = self.env.ref("his_hr_recruitment.hr_applicant_view_form_his_staff_only")
        # le formulaire natif porte les sous-vues de Campus+ (rejeu CI) : les candidatures
        # du personnel s'ouvrent dans le leur, depuis le menu comme depuis une activite
        self.assertEqual(app.get_formview_id(), view.id)
        self.assertEqual(app.action_his_open_staff_form()["views"][0][0], view.id)
        for user in (self.manager_user, self.talent_user, self.head_user, self.director_user):
            Form(app.with_user(user), view=view)

    def test_request_form_opens_for_each_role(self):
        from odoo.tests import Form

        req = self._request(reason="outside", job_id=False, job_title="Archivist")
        req.action_submit()
        req.with_user(self.head_user).action_check_plan()
        for user in (self.manager_user, self.talent_user, self.head_user, self.director_user):
            Form(req.with_user(user))
