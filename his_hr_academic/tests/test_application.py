import re
from datetime import date

from odoo.tests import HttpCase, tagged

from .common import HisAcadCase


class AppMixin:
    @classmethod
    def _acad_setup(cls):
        env = cls.env
        cls.job = env["hr.job"].create({"name": "Teacher (application test)", "his_academic": True})
        fac = env["his.faculty"].with_context(active_test=False).search([("code", "=", "MI")], limit=1)
        cls.faculty = fac or env["his.faculty"].create({"code": "MI", "name": "MI"})
        cls.modules = env["his.academic.module"].create(
            [{"code": f"TST{i}0N", "name": f"Test module {i}", "faculty_id": cls.faculty.id} for i in range(1, 9)]
        )
        cls.parts = env["his.acad.daypart"].search([], limit=3)

    def _app(self, email="amina@example.dz", **ctx):
        return (
            self.env["hr.applicant"]
            .sudo()
            .with_context(**ctx)
            .create({"partner_name": "Amina Teacher", "email_from": email, "job_id": self.job.id})
        )

    def _values(self, **kw):
        vals = {
            "faculty_id": self.faculty.id,
            "grade": "MCA",
            "module_ids": self.modules[:3].ids,
            "wishes_text": "",
            "daypart_ids": self.parts.ids,
            "teach_ar": True,
            "teach_fr": True,
            "teach_en": False,
            "consent": True,
            "phone": "0550000001",
        }
        vals.update(kw)
        return vals


@tagged("post_install", "-at_install")
class TestApplication(AppMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._acad_setup()

    def test_submission_puts_applicant_in_pool(self):
        app = self._app()
        self.assertEqual(app._his_acad_submit_form(self._values(module_ids=self.modules[2::-1][:3].ids)), [])
        self.assertEqual(app.his_acad_state, "in_pool")
        self.assertEqual(app.his_acad_wish_ids.sorted("sequence").module_id, self.modules[2::-1][:3])
        self.assertEqual(app.his_acad_wish_ids.sorted("sequence").mapped("sequence"), [1, 2, 3])
        self.assertEqual(app.his_acad_daypart_ids, self.parts)
        self.assertTrue(app.his_acad_teach_ar and app.his_acad_teach_fr and not app.his_acad_teach_en)
        self.assertTrue(app.his_pool_consent)
        self.assertEqual(app.his_acad_faculty_id, self.faculty)
        self.assertEqual(app.partner_phone, "0550000001")
        self.assertTrue(app.his_acad_form_on)
        self.assertIn("Form received", app.his_step_ids.mapped("step"))

    def test_consent_is_required(self):
        app = self._app()
        self.assertIn("consent", app._his_acad_submit_form(self._values(consent=False)))
        self.assertEqual(app.his_acad_state, "form_sent")
        self.assertFalse(app.his_acad_wish_ids)

    def test_more_than_six_modules_refused(self):
        app = self._app()
        self.assertIn("modules", app._his_acad_submit_form(self._values(module_ids=self.modules[:7].ids)))
        self.assertIn("modules", app._his_acad_submit_form(self._values(module_ids=[self.modules[0].id] * 2)))
        self.assertIn("modules", app._his_acad_submit_form(self._values(module_ids=[])))

    def test_required_choices(self):
        app = self._app()
        errors = app._his_acad_submit_form(
            self._values(daypart_ids=[], faculty_id=False, teach_ar=False, teach_fr=False)
        )
        self.assertEqual(set(errors), {"dayparts", "faculty", "languages"})

    def test_second_submission_replaces_wishes(self):
        app = self._app()
        app._his_acad_submit_form(self._values())
        self.assertEqual(app._his_acad_submit_form(self._values(module_ids=self.modules[5:7].ids)), [])
        self.assertEqual(app.his_acad_wish_ids.module_id, self.modules[5:7])
        self.assertEqual(len(app.his_acad_wish_ids), 2)

    def test_duplicate_is_merged(self):
        old = self._app()
        old._his_acad_submit_form(self._values())
        new = self._app(email="AMINA@example.dz")
        self.assertEqual(new._his_acad_submit_form(self._values()), [])
        self.assertFalse(old.active)
        self.assertTrue(new.active)
        merged = old.his_step_ids.filtered(lambda s: s.step == "Merged")
        self.assertTrue(merged)
        self.assertIn(new.partner_name, merged.reason)

    def test_identity_suggestion_is_left_for_a_human(self):
        person = self.env["his.person"].create(
            {"name": "Amina Teacher", "email_personnel": "amina@example.dz", "type_personne": "candidat"}
        )
        count = self.env["his.person"].search_count([])
        app = self._app()
        self.assertEqual(app._his_acad_submit_form(self._values()), [])
        self.assertEqual(app.his_staff_suggested_person_id, person)
        self.assertFalse(app.his_staff_person_id)
        self.assertEqual(self.env["his.person"].search_count([]), count, "no second record for the same person")

    def test_closed_step_refuses_the_form(self):
        app = self._app()
        app._his_acad_submit_form(self._values())
        app.sudo().his_acad_state = "shortlisted"
        self.assertEqual(app._his_acad_submit_form(self._values()), ["state"])


@tagged("post_install", "-at_install")
class TestApplicationPage(AppMixin, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._acad_setup()

    def test_page_shows_form_and_accepts_post(self):
        app = self._app()
        url = f"/his/acad/application/{app.his_token}"
        page = self.url_open(url)
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.modules[0].name, page.text)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        data = {
            "csrf_token": csrf,
            "faculty_id": self.faculty.id,
            "grade": "MCB",
            "module_1": self.modules[1].id,
            "module_2": self.modules[0].id,
            "daypart_ids": [p.id for p in self.parts],
            "teach_fr": "on",
            "consent": "on",
            "phone": "0550000002",
        }
        done = self.url_open(url, data=data)
        self.assertEqual(done.status_code, 200)
        self.assertEqual(app.his_acad_state, "in_pool")
        self.assertEqual(app.his_acad_wish_ids.sorted("sequence").module_id, self.modules[1] | self.modules[0])
        self.assertIn("his-acad-done", done.text)

    def test_missing_consent_shows_the_form_again(self):
        app = self._app()
        url = f"/his/acad/application/{app.his_token}"
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.url_open(url).text).group(1)
        page = self.url_open(
            url,
            data={"csrf_token": csrf, "faculty_id": self.faculty.id, "module_1": self.modules[0].id, "teach_fr": "on"},
        )
        self.assertIn("his-acad-error-consent", page.text)
        self.assertEqual(app.his_acad_state, "form_sent")

    def test_expired_link_page(self):
        app = self._app()
        app.his_token_expires_on = date(2020, 1, 1)
        page = self.url_open(f"/his/acad/application/{app.his_token}")
        self.assertIn("his-acad-expired", page.text)
        self.assertNotIn('name="csrf_token"', page.text)

    def test_unknown_link_page(self):
        page = self.url_open("/his/acad/application/not-a-token")
        self.assertIn("his-acad-invalid", page.text)
