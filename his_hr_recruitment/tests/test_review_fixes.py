"""Relecture finale de la PR 3 : chaque constat important a son test."""

from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError

from .common import HisRecruitmentCase


class TestReviewFixes(HisRecruitmentCase):
    def _acts(self, record, user):
        return record.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    # C1 : le deroule ne se saute pas en ecrivant les champs
    def test_workflow_fields_are_not_writable(self):
        app = self._apply()
        with self.assertRaises(AccessError):
            app.with_user(self.manager_user).write({"his_state": "salary"})
        with self.assertRaises(AccessError):
            app.with_user(self.talent_user).write({"his_talent_verdict": "approve"})
        validated = self._validated(email_from="val@cand.test", partner_name="Val Idee")
        with self.assertRaises(AccessError):
            validated.with_user(self.talent_user).write({"his_salary": 200000})
        with self.assertRaises(AccessError):
            validated.with_user(self.talent_user).write({"his_state": "offer"})
        self.assertEqual(validated.sudo().his_salary, 80000)

    def test_terms_writable_during_salary_step(self):
        app = self._evaluated()
        app.with_user(self.talent_user).write({"his_salary": 70000})
        app.with_user(self.manager_user).write({"his_calendar_id": self.env.company.resource_calendar_id.id})
        self.assertEqual(app.sudo().his_salary, 70000)

    # I1 : la lettre d'offre (salaire) n'est pas lisible par la responsable d'equipe
    def test_offer_pdf_hidden_from_team_manager(self):
        app = self._offered()
        Att = self.env["ir.attachment"]
        self.assertFalse(
            Att.with_user(self.manager_user).search([("res_model", "=", "hr.applicant"), ("res_id", "=", app.id)])
        )
        with self.assertRaises(AccessError):
            app.with_user(self.manager_user).read(["his_offer_pdf"])
        self.assertTrue(app.with_user(self.talent_user).his_offer_pdf)

    # I2 : apres une absence, les evaluateurs ont le bon lien
    def test_no_show_then_rebook_gives_fresh_evaluation_tasks(self):
        app, slot = self._booked()
        old = app.sudo().his_manager_input_id
        slot.with_user(self.talent_user).action_no_show()
        self.assertFalse(self._acts(app, self.manager_user).filtered(lambda a: "Evaluate" in a.summary))
        self.assertFalse(old.exists())
        start = fields.Datetime.now().replace(microsecond=0) + timedelta(days=4)
        slot2 = (
            self.env["his.hr.interview.slot"]
            .with_user(self.manager_user)
            .create({"job_id": app.job_id.id, "start": start, "interviewer_ids": [(6, 0, [self.manager_user.id])]})
        )
        self.assertTrue(slot2._his_book(app))
        new = app.sudo().his_manager_input_id
        task = self._acts(app, self.manager_user).filtered(lambda a: "Evaluate" in a.summary)
        self.assertEqual(len(task), 1)
        self.assertIn(new.access_token, task.note)
        self._finish(new)
        app.with_user(self.manager_user).action_his_verdict("approve")
        self.assertEqual(app.his_manager_verdict, "approve")

    # I3 : refuser apres le tri, renvoyer un lien
    def test_talent_refuses_a_running_candidate(self):
        app, slot = self._booked()
        reason = self.env.ref("his_hr_recruitment.refuse_reason_not_fit")
        with self.assertRaises(AccessError):
            app.with_user(self.manager_user).action_his_reject(reason.id)
        app.with_user(self.talent_user).action_his_reject(reason.id)
        self.assertEqual(app.his_state, "refused")
        self.assertFalse(app.active)
        self.assertEqual(slot.state, "cancelled")
        self.assertFalse(slot.calendar_event_id.active)
        self.assertFalse(app.sudo().activity_ids.filtered(lambda a: "Evaluate" in a.summary))

    def test_resend_link_for_offer_and_booking(self):
        app = self._offered()
        app.sudo().write(
            {"his_token_expires_on": fields.Date.today() - timedelta(days=1), "his_offer_expired_listed": True}
        )
        token = app.sudo().his_token
        app.with_user(self.talent_user).action_his_resend_link()
        self.assertNotEqual(app.sudo().his_token, token)
        self.assertTrue(app._his_link_valid())
        self.assertFalse(app.his_offer_expired_listed)
        kept = self._kept(email_from="kept2@cand.test", partner_name="Kim Kept")
        token = kept.sudo().his_token
        kept.with_user(self.talent_user).action_his_resend_link()
        self.assertNotEqual(kept.sudo().his_token, token)

    # I4 : un salarie sans fiche personne n'est jamais embauche une seconde fois
    def test_internal_employee_without_person_goes_to_mobility(self):
        emp = self.env["hr.employee"].create({"name": "Sami Salarie", "work_email": "sami@his.test"})
        emp.sudo().person_id = False
        app = self._validated(partner_name="Sami Salarie", email_from="sami@his.test")
        self.assertEqual(app.his_state, "mobility")

    # I5 : les taches de l'Administration RH sont sur une fiche qu'elle ouvre
    def test_admin_tasks_land_on_records_admin_can_open(self):
        emp = self.env["hr.employee"].create({"name": "Ines Interne", "work_email": "ines@his.test"})
        self._validated(partner_name="Ines Interne", email_from="ines@his.test")
        task = emp.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user)
        self.assertEqual(len(task), 1)
        self.assertIn(self.job_open.name, task.summary)
        emp.with_user(self.admin_user).read(["name"])
        app = self._offered(email_from="fail@cand.test", partner_name="Fanny Fail")
        self.env["hr.employee"].create({"name": "Fanny Fail", "person_id": app.sudo().his_staff_person_id.id})
        app.sudo()._his_answer_offer("accept", "", "10.0.0.7")
        job_task = self.job_open.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user)
        self.assertEqual(len(job_task), 1)
        self.assertIn("Fanny Fail", job_task.summary)
        self.job_open.with_user(self.admin_user).read(["name"])

    # I6 : la decision fixe la fourchette et le budget
    def test_director_records_salary_range_on_decision(self):
        req = self._request(reason="outside", job_id=False, job_title="Archivist")
        req.action_submit()
        req.with_user(self.head_user).action_check_plan()
        req.with_user(self.director_user).write(
            {
                "decision": "recruit",
                "decision_note": "<p>Go</p>",
                "salary_min": 50000,
                "salary_max": 70000,
                "budget": 900000,
            }
        )
        req.with_user(self.director_user).action_decide()
        self.assertEqual(req.sudo().job_id.his_salary_min, 50000)
        self.assertEqual(req.sudo().job_id.his_salary_max, 70000)

    def test_head_records_range_before_plan_check(self):
        req = self._request()
        req.action_submit()
        req.with_user(self.head_user).write({"salary_min": 60000, "salary_max": 80000})
        req.with_user(self.head_user).action_check_plan()
        self.assertEqual(self.staff_job.his_salary_max, 80000)

    # I7 : une demande approuvee ne se fabrique pas
    def test_manager_cannot_forge_request_state(self):
        Req = self.env["his.hr.job.request"].with_user(self.manager_user)
        with self.assertRaises(AccessError):
            Req.create({"job_title": "Forged", "reason": "urgent", "state": "approved"})
        req = self._request()
        with self.assertRaises(AccessError):
            req.write({"state": "approved"})
        with self.assertRaises(AccessError):
            req.write({"hired_count": 5})
        req.write({"logistics": "Two screens"})

    # M2 releve : un creneau reserve ne se deplace pas
    def test_booked_slot_cannot_move(self):
        app, slot = self._booked()
        with self.assertRaises(UserError):
            slot.with_user(self.manager_user).write({"start": slot.start + timedelta(hours=1)})
        free = (
            self.env["his.hr.interview.slot"]
            .with_user(self.manager_user)
            .create({"job_id": app.job_id.id, "start": slot.start + timedelta(days=1)})
        )
        free.write({"start": free.start + timedelta(hours=1)})

    def test_manager_creates_request_through_the_form(self):
        # le client web envoie les valeurs par defaut des champs modifiables du formulaire
        from odoo.tests import Form

        with Form(self.env["his.hr.job.request"].with_user(self.manager_user)) as form:
            form.job_title = "Receptionist"
            form.reason = "replacement"
        self.assertEqual(form.record.state, "draft")
        self.assertEqual(form.record.requester_id, self.manager_user)

    def test_validated_offer_is_frozen(self):
        app = self._validated()
        other = self.env["hr.job"].create({"name": "Other job"})
        for vals in (
            {"job_id": other.id},
            {"partner_name": "Someone Else"},
            {"email_from": "other@example.com"},
            {"partner_phone": "0550000000"},
        ):
            with self.subTest(vals), self.assertRaisesRegex(AccessError, "candidate and the job are fixed"):
                app.with_user(self.talent_user).write(vals)

    def test_candidate_is_editable_before_the_salary_is_submitted(self):
        app = self._evaluated()
        app.with_user(self.talent_user).write({"partner_phone": "0550000000", "email_from": "val2@cand.test"})
        self.assertEqual(app.email_from, "val2@cand.test")

    def test_namesake_is_confirmed_during_the_validation(self):
        app = self._evaluated()
        app.sudo().his_state = "validation"
        app.with_user(self.head_user).write({"his_confirmed_new": True})
        self.assertTrue(app.his_confirmed_new)

    def test_talent_still_writes_to_a_validated_candidate(self):
        app = self._validated()
        stranger = self.env["res.partner"].create({"name": "Stranger", "email": "stranger@cand.test"})
        with self.assertRaisesRegex(AccessError, "fixed"):
            app.with_user(self.talent_user).write({"partner_id": stranger.id})
        contact = self.env["res.partner"].create({"name": app.partner_name, "email": app.email_from})
        app.with_user(self.talent_user).message_post(body="Hello", partner_ids=contact.ids)
        self.assertEqual(app.partner_id, contact)

    def test_applicant_is_not_created_already_validated(self):
        Applicant = self.env["hr.applicant"].with_user(self.talent_user)
        vals = {"partner_name": "Ghost", "job_id": self.env["hr.job"].create({"name": "Plain job"}).id}
        with self.assertRaises(AccessError), self.cr.savepoint():
            Applicant.create({**vals, "his_state": "validated"})
        with self.assertRaises(AccessError), self.cr.savepoint():
            Applicant.with_context(default_his_state="validated").create(vals)

    def test_approved_job_is_duplicated(self):
        job = self._approved_job()
        job.sudo().write({"his_salary_min": 50000, "his_salary_max": 90000})
        copy = job.with_user(self.talent_user).copy()
        self.assertFalse(copy.his_request_id or copy.sudo().his_salary_min)
