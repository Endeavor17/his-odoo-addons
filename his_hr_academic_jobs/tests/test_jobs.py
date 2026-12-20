import re

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, new_test_user, tagged

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


@tagged("post_install", "-at_install")
class TestJobs(HttpCase):
    """Online Jobs: an academic call shows the academic form; a staff job keeps the core page."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.job = env["hr.job"].create({"name": "Teachers MI (jobs test)", "his_academic": True, "is_published": True})
        cls.staff_job = env["hr.job"].create({"name": "Accountant (jobs test)", "is_published": True})
        Faculty = env["his.faculty"].with_context(active_test=False)
        cls.mi = Faculty.search([("code", "=", "MI")], limit=1) or Faculty.create({"code": "MI", "name": "MI"})
        cls.module = env["his.academic.module"].create(
            {"code": "JOB10N", "name": "Jobs module", "faculty_id": cls.mi.id}
        )
        cls.daypart = env.ref("his_hr_academic.daypart_sat_morning")

    def _url(self, job):
        return f"/jobs/apply/{self.env['ir.http']._slug(job)}"

    def _post(self, cv=("cv.pdf", PDF, "application/pdf"), email="web.teacher@example.dz", **extra):
        page = self.url_open(self._url(self.job))
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        data = {
            "csrf_token": csrf,
            "partner_name": "Web Teacher",
            "email_from": email,
            "phone": "0550 00 00 01",
            "faculty_id": self.mi.id,
            "grade": "MCA",
            "degree": "doctorate",
            "hours": "6",
            "name_ar": "أستاذ الويب",
            "university_id": self.env.ref("his_hr_academic.university_001").id,
            "specialization": "Networks",
            "years_teaching": "3",
            "module_1": self.module.id,
            "taught_1": "yes",
            "inspec_1": "yes",
            "lang_1": "fr",
            "years_1": "2",
            "daypart_ids": self.daypart.id,
            "campus": "no",
            "consent": "on",
            **extra,
        }
        files = {"cv": cv} if cv else None
        return self.url_open(f"/his/acad/jobs/apply/{self.job.id}", data=data, files=files)

    def _apps(self, email="web.teacher@example.dz"):
        return self.env["hr.applicant"].sudo().search([("email_from", "=", email)])

    def test_apply_page_has_the_his_header(self):
        page = self.url_open(self._url(self.job))
        self.assertIn('class="his-acad-hero"', page.text)
        self.assertIn("/his_hr_academic/static/img/his_logo_white.png", page.text)

    def test_academic_job_shows_academic_form(self):
        page = self.url_open(self._url(self.job))
        self.assertEqual(page.status_code, 200)
        self.assertIn("Modules you wish to teach", page.text)
        self.assertIn('data-captcha="his_acad_apply"', page.text)
        self.assertIn('name="cv"', page.text)

    def test_post_creates_pool_applicant_without_link_mail(self):
        page = self._post()
        self.assertEqual(page.status_code, 200)
        app = self._apps()
        self.assertEqual(len(app), 1)
        self.assertEqual((app.job_id, app.his_acad_state, app.partner_name), (self.job, "in_pool", "Web Teacher"))
        self.assertEqual(app.his_acad_wish_ids.module_id, self.module)
        cv = self.env["ir.attachment"].sudo().search([("res_model", "=", "hr.applicant"), ("res_id", "=", app.id)])
        self.assertEqual(cv.mapped("name"), ["cv.pdf"])
        mails = self.env["mail.mail"].sudo().search([("email_to", "ilike", "web.teacher@example.dz")])
        self.assertFalse(mails.filtered(lambda m: "/his/acad/application/" in (m.body_html or "")))

    def test_staff_job_keeps_core_form(self):
        page = self.url_open(self._url(self.staff_job))
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("Modules you wish to teach", page.text)

    def test_bad_cv_file_refused(self):
        for cv in (
            ("cv.exe", b"MZ\x90\x00binary", "application/octet-stream"),
            ("cv.pdf", b"not a pdf", "application/pdf"),
        ):
            with self.subTest(name=cv[0]):
                page = self._post(cv=cv)
                self.assertIn("his-acad-error-cv", page.text)
        page = self._post(cv=("big.pdf", PDF + b"0" * (5 * 1024 * 1024), "application/pdf"))
        self.assertIn("his-acad-error-cv", page.text)
        self.assertFalse(self._apps())

    def test_missing_answers_create_nothing(self):
        page = self._post(consent="")
        self.assertIn("his-acad-error-consent", page.text)
        self.assertFalse(self._apps())

    def test_missing_arabic_name_creates_nothing(self):
        page = self._post(name_ar="")
        self.assertIn("his-acad-error-name_ar", page.text)
        self.assertFalse(self._apps())

    def test_post_stores_the_v2_answers(self):
        self._post()
        app = self._apps()
        self.assertEqual(
            (app.his_acad_name_ar, app.his_acad_specialization, app.his_acad_years_teaching),
            ("أستاذ الويب", "Networks", 3),
        )
        self.assertEqual(app.his_acad_wish_ids.language, "fr")

    def test_missing_degree_creates_nothing(self):
        page = self._post(degree="")
        self.assertIn("his-acad-error-degree", page.text)
        self.assertFalse(self._apps())

    def test_core_form_refused_for_unpublished_or_academic_job(self):
        hidden = self.env["hr.job"].create({"name": "Hidden staff job (jobs test)"})
        pool = self.env.ref("his_hr_academic.job_acad_pool")
        for job, email in (
            (hidden, "core.staff@example.dz"),
            (pool, "core.pool@example.dz"),
            (self.job, "core.call@example.dz"),
        ):
            with self.subTest(job=job.name):
                page = self.url_open(self._url(self.job))
                csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
                data = {"csrf_token": csrf, "job_id": job.id, "partner_name": "Core Form", "email_from": email}
                self.url_open("/website/form/hr.applicant", data=data)
                self.assertFalse(self._apps(email))

    def test_jobs_post_with_existing_email_does_not_archive_it(self):
        first = (
            self.env["hr.applicant"]
            .sudo()
            .with_context(his_acad_form_filled=True)
            .create({"partner_name": "Real Teacher", "email_from": "web.teacher@example.dz", "job_id": self.job.id})
        )
        first.his_acad_state = "in_pool"
        self._post()
        self.assertTrue(first.active)
        self.assertEqual(len(self._apps()), 2)

    def test_no_odoo_sample_text_on_jobs(self):
        pool = self.env.ref("his_hr_academic.job_acad_pool").with_context(lang="en_US")
        self.assertFalse(pool.website_description)
        self.assertFalse(pool.job_details)
        self.assertFalse(self.job.website_description)

    def test_public_lead_form_stays_closed(self):
        """website auto-installs website_crm: the admissions pipeline must not get a public form."""
        data = {"contact_name": "Spam", "email_from": "lead.spam@example.dz", "name": "Hello", "description": "x"}
        self.url_open("/website/form/crm.lead", data=data)
        self.assertFalse(self.env["crm.lead"].sudo().search([("email_from", "=", "lead.spam@example.dz")]))

    def test_staff_job_is_published_with_its_request(self):
        talent = new_test_user(self.env, login="jobs.talent", groups="base.group_user,his_hr_dossier.group_hr_talent")
        Job = self.env["hr.job"].with_user(talent)
        with self.assertRaises(AccessError), self.cr.savepoint():
            Job.create({"name": "Side door", "his_staff": True, "is_published": True})
        job = Job.create({"name": "Side door", "his_staff": True})
        with self.assertRaises(AccessError):
            job.write({"is_published": True})
        self.staff_job.with_user(talent).write({"is_published": False})
