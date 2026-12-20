import re
from datetime import date
from email.message import EmailMessage

from odoo.exceptions import AccessError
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

    def _wishes(self, modules):
        return [
            {"module_id": m.id, "taught_before": "yes", "in_specialty": "yes", "language": "fr", "years_taught": 2}
            for m in modules
        ]

    def _post_data(self, csrf, **kw):
        """A complete POST of the form (classroom wishes 1 and 2, Campus+ no)."""
        data = {
            "csrf_token": csrf,
            "faculty_id": self.faculty.id,
            "grade": "MCB",
            "degree": "magister",
            "hours": "no_limit",
            "name_ar": "أمينة أستاذة",
            "university_id": self.env.ref("his_hr_academic.university_001").id,
            "specialization": "Algebra",
            "years_teaching": "4",
            "module_1": self.modules[1].id,
            "taught_1": "yes",
            "inspec_1": "no",
            "lang_1": "fr_en",
            "years_1": "10",
            "module_2": self.modules[0].id,
            "taught_2": "no",
            "inspec_2": "yes",
            "lang_2": "fr",
            "years_2": "0",
            "daypart_ids": [p.id for p in self.parts],
            "campus": "no",
            "consent": "on",
            "phone": "0550000002",
        }
        data.update(kw)
        return {k: v for k, v in data.items() if v is not None}

    def _values(self, module_ids=None, **kw):
        modules = self.env["his.academic.module"].browse(self.modules[:3].ids if module_ids is None else module_ids)
        vals = {
            "faculty_id": self.faculty.id,
            "grade": "MCA",
            "degree": "doctorate",
            "hours": "6",
            "wishes": self._wishes(modules),
            "wishes_text": "",
            "daypart_ids": self.parts.ids,
            "days_unknown": False,
            "consent": True,
            "phone": "0550000001",
            "name_ar": "أمينة أستاذة",
            "university_id": self.env.ref("his_hr_academic.university_001").id,
            "university_other": "",
            "specialization": "Algebra",
            "years_teaching": 7,
            "campus": "no",
            "online_wishes": [],
            "tool_ids": [],
        }
        vals.update(kw)
        return vals


@tagged("post_install", "-at_install")
class TestApplication(AppMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._acad_setup()

    def test_pool_views_show_degree_and_hours(self):
        views = self.env["hr.applicant"].get_views(
            [
                (self.env.ref("his_hr_academic.hr_applicant_view_list_his_academic").id, "list"),
                (self.env.ref("his_hr_academic.hr_applicant_view_search_his_academic").id, "search"),
            ]
        )["views"]
        for field in ("his_acad_degree", "his_acad_weekly_hours"):
            self.assertIn(f'name="{field}"', views["list"]["arch"])
        for name in ("group_grade", "group_degree", "group_hours"):
            self.assertIn(f'name="{name}"', views["search"]["arch"])

    def test_hr_screens_show_the_v2_answers(self):
        views = self.env["hr.applicant"].get_views(
            [
                (self.env.ref("his_hr_academic.hr_applicant_view_list_his_academic").id, "list"),
                (self.env.ref("his_hr_academic.hr_applicant_view_search_his_academic").id, "search"),
                (self.env.ref("his_hr_academic.hr_applicant_view_form_his_academic").id, "form"),
            ]
        )["views"]
        for field in ("his_acad_university_id", "his_acad_years_teaching"):
            self.assertIn(f'name="{field}"', views["list"]["arch"])
        for name in ("taught_before", "campus", "group_university", "his_acad_university_id"):
            self.assertIn(f'name="{name}"', views["search"]["arch"])
        for name in (
            "his_acad_online_wish_ids",
            'name="campus"',
            "his_acad_name_ar",
            "his_acad_tool_ids",
            "years_taught",
        ):
            self.assertIn(name, views["form"]["arch"])
        # The filters work on real data.
        app = self._app()
        app._his_acad_submit_form(self._values())
        Applicant = self.env["hr.applicant"]
        self.assertIn(app, Applicant.search([("his_acad_wish_ids.taught_before", "=", "yes")]))
        self.assertNotIn(app, Applicant.search([("his_acad_campus", "=", "yes")]))

    def test_new_labels_translated(self):
        # A msgid already in the .po loads for a new field only through its "#:" reference.
        expected = {
            "fr_FR": ("Autre", "Heures disponibles par semaine", "Rang académique"),
            "ar_001": ("أخرى", "الساعات المتاحة أسبوعيًا", "الرتبة الأكاديمية"),
        }
        search = self.env.ref("his_hr_academic.hr_applicant_view_search_his_academic").id
        for lang, (other, hours, rank) in expected.items():
            with self.subTest(lang=lang):
                self.env["res.lang"]._activate_lang(lang)
                self.env["ir.module.module"]._load_module_terms(["his_hr_academic"], [lang], overwrite=True)
                env = self.env(context=dict(self.env.context, lang=lang))
                fields = env["hr.applicant"]._fields
                self.assertEqual(dict(fields["his_acad_degree"]._description_selection(env))["other"], other)
                self.assertEqual(fields["his_acad_weekly_hours"]._description_string(env), hours)
                arch = env["hr.applicant"].get_views([(search, "search")])["views"]["search"]["arch"]
                self.assertRegex(arch, rf'name="group_grade"[^>]*string="{rank}"')

    def test_submission_puts_applicant_in_pool(self):
        app = self._app()
        self.assertEqual(app._his_acad_submit_form(self._values(module_ids=self.modules[2::-1][:3].ids)), [])
        self.assertEqual(app.his_acad_state, "in_pool")
        self.assertEqual(app.his_acad_wish_ids.sorted("sequence").module_id, self.modules[2::-1][:3])
        self.assertEqual(app.his_acad_wish_ids.sorted("sequence").mapped("sequence"), [1, 2, 3])
        self.assertEqual(app.his_acad_daypart_ids, self.parts)
        self.assertEqual((app.his_acad_teach_ar, app.his_acad_teach_fr, app.his_acad_teach_en), (False, True, False))
        self.assertTrue(app.his_pool_consent)
        self.assertEqual(app.his_acad_faculty_id, self.faculty)
        self.assertEqual(app.partner_phone, "0550000001")
        self.assertEqual(
            (app.his_acad_grade, app.his_acad_degree, app.his_acad_weekly_hours), ("MCA", "doctorate", "6")
        )
        self.assertTrue(app.his_acad_form_on)
        self.assertIn("Form received", app.his_step_ids.mapped("step"))

    def test_consent_is_required(self):
        app = self._app()
        self.assertIn("consent", app._his_acad_submit_form(self._values(consent=False)))
        self.assertEqual(app.his_acad_state, "form_sent")
        self.assertFalse(app.his_acad_wish_ids)

    def test_more_than_three_modules_refused(self):
        app = self._app()
        self.assertIn("modules", app._his_acad_submit_form(self._values(module_ids=self.modules[:4].ids)))
        self.assertIn("modules", app._his_acad_submit_form(self._values(module_ids=[self.modules[0].id] * 2)))
        self.assertIn("modules", app._his_acad_submit_form(self._values(module_ids=[])))

    def test_required_choices(self):
        app = self._app()
        errors = app._his_acad_submit_form(self._values(daypart_ids=[], faculty_id=False))
        self.assertEqual(set(errors), {"dayparts", "faculty"})

    def test_rank_degree_hours_required(self):
        app = self._app()
        for key in ("grade", "degree", "hours"):
            with self.subTest(key=key):
                self.assertEqual(app._his_acad_submit_form(self._values(**{key: False})), [key])
        self.assertEqual(app.his_acad_state, "form_sent")

    def test_unknown_degree_or_hours_refused(self):
        app = self._app()
        for key, value in (("degree", "phd"), ("hours", "99"), ("grade", "XYZ")):
            with self.subTest(key=key):
                self.assertEqual(app._his_acad_submit_form(self._values(**{key: value})), [key])
        self.assertFalse(app.his_acad_degree or app.his_acad_weekly_hours)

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

    def test_page_has_the_his_header(self):
        page = self.url_open(f"/his/acad/application/{self._app().his_token}")
        self.assertIn('class="his-acad-hero"', page.text)
        self.assertIn("/his_hr_academic/static/img/his_logo_white.png", page.text)
        self.assertIn('alt="HIS University"', page.text)
        # The other states keep the logo band, without the photo.
        invalid = self.url_open("/his/acad/application/not-a-token")
        self.assertIn("his-acad-band", invalid.text)
        self.assertNotIn('class="his-acad-hero"', invalid.text)
        for img in ("his_logo_white.png", "teaching_hero.jpg"):
            self.assertEqual(self.url_open(f"/his_hr_academic/static/img/{img}").status_code, 200)

    def test_page_shows_form_and_accepts_post(self):
        app = self._app()
        url = f"/his/acad/application/{app.his_token}"
        page = self.url_open(url)
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.modules[0].name, page.text)
        self.assertIn('name="degree"', page.text)
        self.assertIn('name="hours"', page.text)
        for name in ('name="name_ar"', 'name="university_id"', 'value="other"', 'name="lang_1"', "<optgroup"):
            self.assertIn(name, page.text)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        data = self._post_data(csrf)
        done = self.url_open(url, data=data)
        self.assertEqual(done.status_code, 200)
        self.assertEqual(app.his_acad_state, "in_pool")
        self.assertEqual(app.his_acad_wish_ids.sorted("sequence").module_id, self.modules[1] | self.modules[0])
        self.assertIn("his-acad-done", done.text)
        self.assertEqual((app.his_acad_degree, app.his_acad_weekly_hours), ("magister", "no_limit"))
        first = app.his_acad_wish_ids.sorted("sequence")[0]
        self.assertEqual(
            (first.taught_before, first.in_specialty, first.language, first.years_taught), ("yes", "no", "fr_en", 10)
        )
        self.assertEqual((app.his_acad_years_teaching, app.his_acad_campus), (4, "no"))

    def test_campus_text_boxes_shown_on_a_blank_form(self):
        sem = self.env["his.academic.semester"].create(
            {"academic_year": "2098-2099", "season": "spring", "date_start": "2099-02-01", "date_end": "2099-06-30"}
        )
        group = self.env["his.academic.group"].create({"name": "V2-PAGE-G1", "semester_id": sem.id})
        self.env["his.academic.course"].create(
            {"semester_id": sem.id, "group_id": group.id, "module_id": self.modules[7].id, "mode": "flipped"}
        )
        page = self.url_open(f"/his/acad/application/{self._app().his_token}")
        for name in ("flipped_definition", "concerns", "handling"):
            self.assertIn(f'<textarea class="form-control" name="{name}"', page.text)

    def test_error_keeps_every_answer(self):
        app = self._app()
        url = f"/his/acad/application/{app.his_token}"
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.url_open(url).text).group(1)
        page = self.url_open(url, data=self._post_data(csrf, consent=None, days_unknown="on"))
        self.assertIn("his-acad-error-consent", page.text)
        self.assertRegex(page.text, r'name="taught_1" value="yes"[^>]*checked')
        self.assertRegex(page.text, r'name="inspec_2" value="yes"[^>]*checked')
        self.assertRegex(page.text, r'<option[^>]*value="fr_en"[^>]*selected')
        self.assertRegex(page.text, r'name="days_unknown"[^>]*checked')
        self.assertIn('value="Algebra"', page.text)
        self.assertEqual(app.his_acad_state, "form_sent")

    def test_zero_years_shown_again(self):
        app = self._app()
        url = f"/his/acad/application/{app.his_token}"
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.url_open(url).text).group(1)
        page = self.url_open(url, data=self._post_data(csrf, consent=None, years_teaching="0"))
        self.assertRegex(page.text, r'name="years_teaching"[^>]*value="0"')
        self.assertRegex(page.text, r'<option value="0"[^>]*selected')  # years_2 = 0

    def test_campus_answers_kept_after_an_error_in_arabic(self):
        self.env["res.lang"]._activate_lang("ar_001")
        sem = self.env["his.academic.semester"].create(
            {"academic_year": "2098-2099", "season": "spring", "date_start": "2099-02-01", "date_end": "2099-06-30"}
        )
        group = self.env["his.academic.group"].create({"name": "V2-AR-G1", "semester_id": sem.id})
        online = self.modules[7]
        self.env["his.academic.course"].create(
            {"semester_id": sem.id, "group_id": group.id, "module_id": online.id, "mode": "flipped"}
        )
        tool = self.env.ref("his_hr_academic.tool_quiz")
        app = self._app()
        url = f"/his/acad/application/{app.his_token}?lang=ar_001"
        page = self.url_open(url)
        action = re.search(r'<form method="post" action="([^"]+)"', page.text).group(1).replace("&amp;", "&")
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        data = self._post_data(
            csrf,
            consent=None,
            campus="yes",
            omodule_1=online.id,
            otaught_1="no",
            oinspec_1="yes",
            olang_1="ar_en",
            oyears_1="1",
            flipped_level="good",
            flipped_definition="Cours avant la seance",
            redesigned="no",
            concerns="Reseau",
            handling="Videos",
            recorded_before="yes",
            recording_ok="no",
            level_ar="fluent",
            level_fr="basic",
            level_en="none",
            tool_ids=[tool.id],
        )
        answer = self.url_open(action, data=data)
        self.assertEqual(answer.status_code, 200)
        self.assertIn('dir="rtl"', answer.text)
        self.assertIn("his-acad-error-consent", answer.text)
        checked = r'<input(?=[^>]*name="%s")(?=[^>]*value="%s")[^>]*checked'
        for pattern in (
            checked % ("campus", "yes"),
            checked % ("otaught_1", "no"),
            checked % ("recording_ok", "no"),
            checked % ("tool_ids", tool.id),
            r'<option[^>]*value="good"[^>]*selected',
            r'<option[^>]*value="%s"[^>]*selected' % online.id,
        ):
            self.assertRegex(answer.text, pattern)
        self.assertIn("Cours avant la seance", answer.text)
        self.assertEqual(app.his_acad_state, "form_sent")

    def test_other_university_by_post(self):
        app = self._app()
        url = f"/his/acad/application/{app.his_token}"
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.url_open(url).text).group(1)
        missing = self.url_open(url, data=self._post_data(csrf, university_id="other"))
        self.assertIn("his-acad-error-university", missing.text)
        self.assertRegex(missing.text, r'<option[^>]*value="other"[^>]*selected')
        self.url_open(url, data=self._post_data(csrf, university_id="other", university_other="Univ. Lyon 2"))
        self.assertEqual((app.his_acad_state, app.his_acad_university_other), ("in_pool", "Univ. Lyon 2"))

    def test_old_application_with_six_wishes_still_opens(self):
        app = self._app()
        app.sudo().write(
            {
                "his_acad_wish_ids": [
                    (0, 0, {"sequence": r, "module_id": m.id}) for r, m in enumerate(self.modules[:6], 1)
                ]
            }
        )
        page = self.url_open(f"/his/acad/application/{app.his_token}")
        self.assertEqual(page.status_code, 200)
        self.assertIn('name="module_3"', page.text)
        self.assertNotIn('name="module_4"', page.text)

    def test_saved_answers_shown_again(self):
        app = self._app()
        self.assertEqual(app._his_acad_submit_form(self._values(degree="magister", hours="no_limit")), [])
        page = self.url_open(f"/his/acad/application/{app.his_token}")
        self.assertRegex(page.text, r'<option[^>]*value="magister"[^>]*selected')
        self.assertRegex(page.text, r'<option[^>]*value="no_limit"[^>]*selected')

    def test_missing_consent_shows_the_form_again(self):
        app = self._app()
        url = f"/his/acad/application/{app.his_token}"
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.url_open(url).text).group(1)
        page = self.url_open(
            url,
            data={"csrf_token": csrf, "faculty_id": self.faculty.id, "module_1": self.modules[0].id},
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
        self.assertEqual(page.status_code, 404)
        self.assertIn("his-acad-invalid", page.text)

    def test_language_kept_after_post(self):
        self.env["res.lang"]._activate_lang("ar_001")
        app = self._app()
        url = f"/his/acad/application/{app.his_token}?lang=ar_001"
        page = self.url_open(url)
        self.assertIn('dir="rtl"', page.text)
        action = re.search(r'<form method="post" action="([^"]+)"', page.text).group(1).replace("&amp;", "&")
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        self.assertIn('name="lang_1"', page.text)
        answer = self.url_open(action, data={"csrf_token": csrf, "faculty_id": self.faculty.id})
        self.assertIn('dir="rtl"', answer.text)


@tagged("post_install", "-at_install")
class TestApplicationReview(AppMixin, HisAcadCase):
    """Revue 4.2."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._acad_setup()

    def test_old_link_after_merge_keeps_the_new_application(self):
        old = self._app()
        old._his_acad_submit_form(self._values())
        new = self._app(email="AMINA@example.dz")
        new._his_acad_submit_form(self._values())
        self.assertFalse(old.active)
        stale = old.with_context(active_test=False)
        self.assertEqual(stale._his_acad_submit_form(self._values()), ["state"])
        self.assertTrue(new.active)

    def test_unknown_daypart_ignored(self):
        app = self._app()
        self.assertEqual(app._his_acad_submit_form(self._values(daypart_ids=[*self.parts.ids, 999999])), [])
        self.assertEqual(app.his_acad_daypart_ids, self.parts)

    def test_archived_choices_refused(self):
        self.modules[0].active = False
        app = self._app()
        self.assertIn("modules", app._his_acad_submit_form(self._values()))

    def test_suggested_person_alone_does_not_merge(self):
        person = self.env["his.person"].create(
            {"name": "Amina Teacher", "email_personnel": "shared@example.dz", "type_personne": "candidat"}
        )
        first = self._app(email="first@example.dz")
        first.sudo().his_staff_suggested_person_id = person
        first._his_acad_submit_form(self._values())
        second = self._app(email="second@example.dz")
        second.sudo().his_staff_suggested_person_id = person
        second._his_acad_submit_form(self._values())
        self.assertTrue(first.active)

    def test_faculty_affairs_creates_and_edits_calls_only(self):
        fa = self.env["hr.job"].with_user(self.users["hr"])
        with self.assertRaises(AccessError):
            fa.create({"name": "Squat", "his_academic": True, "alias_name": "probe-squat"})
        call = fa.create({"name": "Spring call", "his_academic": True, "no_of_recruitment": 3})
        call.write({"name": "Spring 2027 call"})
        self.assertEqual(call.name, "Spring 2027 call")
        with self.assertRaises(AccessError):
            call.write({"alias_defaults": "{'interviewer_ids': [(4, 2)]}"})
        staff = self.env["hr.job"].create({"name": "Staff (review)", "his_staff": True})
        with self.assertRaises(AccessError):
            staff.with_user(self.users["hr"]).write({"name": "Renamed"})


@tagged("post_install", "-at_install")
class TestApplicationMail(AppMixin, HisAcadCase):
    """career@ is forwarded to a teaching call's alias: each mail must become an
    academic applicant with its CV, and get the personal link to the form."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._acad_setup()
        domain = cls.env.company.alias_domain_id or cls.env["mail.alias.domain"].create({"name": "test.example.com"})
        cls.env.company.alias_domain_id = domain
        cls.job.sudo().write({"alias_name": "teach-test", "alias_domain_id": domain.id})
        cls.domain = domain.name

    def test_mail_to_call_alias_creates_applicant_and_sends_link(self):
        for user in self.env.ref("his_hr_academic.group_acad_hr").all_user_ids.filtered(lambda u: not u.email):
            user.email = user.login if "@" in user.login else "%s@his.test" % user.login
        msg = EmailMessage()
        msg["From"] = "Karim Prof <karim.prof@example.dz>"
        msg["To"] = f"teach-test@{self.domain}"
        msg["Subject"] = "Candidature"
        msg["Message-Id"] = "<intake-test-1@example.dz>"
        msg.set_content("Veuillez trouver mon CV ci-joint.")
        msg.add_attachment(b"%PDF-1.4 test", maintype="application", subtype="pdf", filename="cv.pdf")
        self.env["mail.thread"].sudo().message_process(False, msg.as_string())

        app = self.env["hr.applicant"].sudo().search([("email_from", "ilike", "karim.prof@example.dz")])
        self.assertEqual(len(app), 1)
        self.assertEqual(app.job_id, self.job)
        self.assertTrue(app.his_is_academic)
        self.assertEqual(app.his_acad_state, "form_sent")
        cv = self.env["ir.attachment"].sudo().search([("res_model", "=", "hr.applicant"), ("res_id", "=", app.id)])
        self.assertIn("cv.pdf", cv.mapped("name"))
        link = self.env["mail.mail"].sudo().search([("body_html", "like", app.his_token)])
        self.assertTrue(link, "the form link was not mailed")
        self.assertIn("karim.prof@example.dz", link[0].email_to or link[0].recipient_ids.email or "")
        # Sans fiche (le lien agit au nom du candidat) ; sa reponse va aux Affaires professorales.
        self.assertFalse(link[0].model)
        faculty = self.env.ref("his_hr_academic.group_acad_hr").all_user_ids.filtered("active")
        self.assertTrue(any(user.email and user.email in (link[0].reply_to or "") for user in faculty))
