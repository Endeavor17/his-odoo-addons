import re

from odoo.tests import HttpCase, tagged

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
            "module_1": self.module.id,
            "daypart_ids": self.daypart.id,
            "teach_fr": "on",
            "consent": "on",
            **extra,
        }
        files = {"cv": cv} if cv else None
        return self.url_open(f"/his/acad/jobs/apply/{self.job.id}", data=data, files=files)

    def _apps(self, email="web.teacher@example.dz"):
        return self.env["hr.applicant"].sudo().search([("email_from", "=", email)])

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
