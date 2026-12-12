from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import HisAcadCase


@tagged("post_install", "-at_install")
class TestApplicant(HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.acad_job = cls.env["hr.job"].create({"name": "Teacher MI (test)", "his_academic": True})
        cls.staff_job = cls.env["hr.job"].create(
            {"name": "Accountant (acad test)", "his_staff": True, "his_requester_id": cls.plain.id}
        )

    def _apply(self, job=None, email="teacher@example.dz", **ctx):
        Applicant = self.env["hr.applicant"].sudo().with_context(**ctx)
        return Applicant.create(
            {"partner_name": "Amina Teacher", "email_from": email, "job_id": (job or self.acad_job).id}
        )

    def _mails(self, email):
        return self.env["mail.mail"].sudo().search([("email_to", "ilike", email)])

    def _steps(self, app):
        return self.env["his.acad.step"].sudo().search([("res_model", "=", "hr.applicant"), ("res_id", "=", app.id)])

    def test_academic_applicant_gets_form_link(self):
        app = self._apply()
        self.assertTrue(app.his_is_academic)
        self.assertEqual(app.his_acad_state, "form_sent")
        self.assertTrue(app.sudo().his_token)
        mails = self._mails("teacher@example.dz")
        self.assertEqual(len(mails), 1)
        self.assertIn(f"/his/acad/application/{app.sudo().his_token}", mails.body_html)
        self.assertEqual(set(self._steps(app).mapped("step")), {"CV registered", "Form sent"})

    def test_form_filled_context_skips_the_link(self):
        app = self._apply(his_acad_form_filled=True)
        self.assertEqual(app.his_acad_state, "cv_registered")
        self.assertFalse(self._mails("teacher@example.dz"))

    def test_staff_applicant_untouched(self):
        app = self._apply(job=self.staff_job, email="staff@example.dz")
        self.assertEqual(app.his_state, "review")
        self.assertFalse(app.his_acad_state)
        self.assertFalse(app.his_is_academic)

    def test_academic_applicant_has_no_staff_step(self):
        app = self._apply()
        self.assertFalse(app.his_state)
        self.assertFalse(app.his_is_staff)

    def test_state_not_writable_by_hand(self):
        app = self._apply()
        with self.assertRaises(AccessError):
            app.with_user(self.users["hr"]).write({"his_acad_state": "in_pool"})

    def test_faculty_affairs_sees_only_academic_applicants(self):
        acad = self._apply()
        staff = self._apply(job=self.staff_job, email="staff@example.dz")
        self.env.invalidate_all()
        found = self.env["hr.applicant"].with_user(self.users["hr"]).search([("id", "in", (acad | staff).ids)])
        self.assertEqual(found, acad)
        created = (
            self.env["hr.applicant"]
            .with_user(self.users["hr"])
            .create({"partner_name": "Paper CV", "email_from": "paper@example.dz", "job_id": self.acad_job.id})
        )
        self.assertEqual(created.sudo().his_acad_state, "form_sent")
        with self.assertRaises(AccessError):
            self.env["hr.applicant"].with_user(self.users["hr"]).create(
                {"partner_name": "Staff", "email_from": "s2@example.dz", "job_id": self.staff_job.id}
            )

    def test_programme_head_reads_but_cannot_write(self):
        app = self._apply()
        self.env.invalidate_all()
        head = self.users["pedagogy"]
        self.assertEqual(self.env["hr.applicant"].with_user(head).search([("id", "=", app.id)]), app)
        with self.assertRaises(AccessError):
            app.with_user(head).write({"partner_phone": "0550000000"})

    def test_plain_employee_sees_no_applicant(self):
        app = self._apply()
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.env["hr.applicant"].with_user(self.plain).search([("id", "=", app.id)])

    def test_typed_contact_is_kept(self):
        # Le coeur renommerait le contact trouve par l'email : la fiche saisie est gardee.
        partner = self.env["res.partner"].create({"name": "Someone Else", "email": "teacher@example.dz"})
        app = self._apply()
        app.write({"partner_name": "Amina Renamed"})
        self.assertEqual(partner.name, "Someone Else")
        self.assertFalse(app.partner_id)

    def test_dayparts_are_seeded(self):
        parts = self.env["his.acad.daypart"].search([])
        self.assertEqual(len(parts), 12)
        self.assertEqual(set(parts.mapped("period")), {"morning", "afternoon"})

    # --- Revue 4.1 -----------------------------------------------------------------------

    def test_fa_cannot_move_applicant_to_staff_job(self):
        app = self._apply()
        with self.assertRaises(AccessError):
            app.with_user(self.users["hr"]).write({"job_id": self.staff_job.id})
        with self.assertRaises(AccessError):
            app.with_user(self.users["hr"]).write({"his_is_academic": False})

    def test_track_flags_exclusive(self):
        with self.assertRaises(ValidationError):
            self.env["hr.job"].create({"name": "Both (test)", "his_academic": True, "his_staff": True})
        self._apply()
        with self.assertRaises(UserError):
            self.acad_job.with_user(self.users["hr"]).write({"his_academic": False})
        with self.assertRaises(AccessError):
            self.staff_job.with_user(self.users["hr"]).write({"name": "Renamed"})
        call = self.env["hr.job"].with_user(self.users["hr"]).create({"name": "New call", "his_academic": True})
        self.assertTrue(call.his_academic)

    def test_interviewers_only_by_recruitment_users(self):
        app = self._apply()
        with self.assertRaises(AccessError):
            app.with_user(self.users["hr"]).write({"interviewer_ids": [(4, self.users["pedagogy"].id)]})
        with self.assertRaises(AccessError):
            self.acad_job.with_user(self.users["hr"]).write({"interviewer_ids": [(4, self.users["pedagogy"].id)]})
        self.assertFalse(self.users["pedagogy"].has_group("hr_recruitment.group_hr_recruitment_interviewer"))

    def test_protected_fields_not_set_on_create(self):
        with self.assertRaises(AccessError):
            self.env["hr.applicant"].with_user(self.users["hr"]).create(
                {
                    "partner_name": "X",
                    "email_from": "x@example.dz",
                    "job_id": self.acad_job.id,
                    "his_acad_state": "in_pool",
                }
            )

    def test_interviewer_programme_head_gets_the_academic_form(self):
        head = self.users["pedagogy"]
        head.sudo().group_ids = [(4, self.env.ref("hr_recruitment.group_hr_recruitment_interviewer").id)]
        form = self.env.ref("his_hr_academic.hr_applicant_view_form_his_academic")
        self.env.invalidate_all()
        view = self.env["hr.applicant"].with_user(head).get_view(form.id, "form")
        self.assertEqual(view["id"], form.id)

    def test_academic_users_can_open_the_chatter_fields(self):
        # Le fil de discussion lit talent_pool_ids (vu au rendu : formulaire en erreur).
        app = self._apply()
        for key in ("hr", "pedagogy"):
            self.env.invalidate_all()
            self.assertFalse(app.with_user(self.users[key]).talent_pool_ids)
