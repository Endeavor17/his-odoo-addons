import re
from datetime import date

from lxml import html
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin


class RenewalMixin:
    @classmethod
    def _renewal_setup(cls):
        cls._contract_setup()
        cls.semester.renewal_deadline = "2027-06-20"
        cls.next_semester = cls.env["his.academic.semester"].create(
            {"academic_year": "2027-2028", "season": "fall", "date_start": "2027-10-01", "date_end": "2028-02-01"}
        )

    @classmethod
    def _signed_teacher(cls, name, email, state="signed"):
        person = (
            cls.env["his.person"]
            .sudo()
            .create({"name": name, "type_personne": "enseignant", "rang_academique": "MCA", "email": email})
        )
        sheet = (
            cls.env["his.acad.sheet"]
            .sudo()
            .create(
                {
                    "person_id": person.id,
                    "semester_id": cls.semester.id,
                    "line_ids": [
                        (0, 0, {"module_id": cls.mod_a.id, "mode": "classroom", "hours_lecture": 1.5, "weeks": 12})
                    ],
                }
            )
        )
        sheet.state = "accepted"
        contract = cls.env["his.acad.contract"].sudo()._his_from_lines(sheet.line_ids)
        contract._his_portal_user()
        contract.state = state
        person.partner_id.user_ids.password = f"Renew-{name.split()[0]}-2027"
        return contract

    def _open(self, user_key="hr"):
        return (
            self.semester.with_user(self.users[user_key])
            .with_context(his_acad_today=date(2027, 6, 1))
            .action_his_open_renewal()
        )

    def _renewal_mails(self, email):
        # The portal invitation sent with the contract is not counted.
        return self.env["mail.mail"].sudo().search([("email_to", "ilike", email), ("model", "=", "his.acad.renewal")])

    def _renewals(self):
        return self.env["his.acad.renewal"].sudo().search([("semester_id", "=", self.semester.id)], order="id")


def profile(env, **kw):
    """The profile answers every renewal now asks (the Google Form's first page)."""
    return {
        "name_ar": "أستاذ التجديد",
        "phone": "0550000009",
        "grade": "MCA",
        "university_id": env.ref("his_hr_academic.university_001").id,
        "university_other": "",
        "specialization": "Algebra",
        "years_teaching": 6,
        "campus": "no",
        "faculty_id": env["his.faculty"].with_context(active_test=True).search([], limit=1).id,
        **kw,
    }


def wishes(*modules, **kw):
    return [
        {"module_id": m.id, "taught_before": "yes", "in_specialty": "yes", "language": "fr", "years_taught": 1, **kw}
        for m in modules
    ]


@tagged("post_install", "-at_install")
class TestRenewal(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls.signed = cls._signed_teacher("Signe Enseignant", "signe@example.dz")
        cls.handed = cls._signed_teacher("Remis Enseignant", "remis@example.dz", state="handed")
        cls.created = cls._signed_teacher("Cree Enseignant", "cree@example.dz", state="created")
        cls.cancelled = cls._signed_teacher("Annule Enseignant", "annule@example.dz", state="cancelled")

    def test_open_creates_one_per_signed_teacher(self):
        self._open()
        renewals = self._renewals()
        self.assertEqual(renewals.person_id, self.signed.person_id | self.handed.person_id)
        self.assertEqual(set(renewals.mapped("state")), {"form_sent"})
        self.assertEqual(renewals.next_semester_id, self.next_semester)
        self.assertEqual(renewals.mapped("deadline"), [date(2027, 6, 20)] * 2)
        mails = self._renewal_mails("signe@example.dz")
        self.assertEqual(len(mails), 1)
        self.assertIn("/my/teaching", mails.body_html)
        self.assertTrue(renewals[0].his_step_ids, "opening is logged")

    def test_open_only_by_faculty_affairs(self):
        with self.assertRaises(AccessError):
            self._open("pedagogy")

    def test_open_needs_deadline_and_next_semester(self):
        self.semester.renewal_deadline = False
        with self.assertRaises(UserError):
            self._open()
        self.semester.renewal_deadline = "2027-06-20"
        self.next_semester.active = False
        with self.assertRaises(UserError):
            self._open()
        self.assertFalse(self._renewals())

    def test_open_twice_no_duplicate(self):
        self._open()
        late = self._signed_teacher("Tardif Enseignant", "tardif@example.dz")
        self._open()
        self.assertEqual(len(self._renewals()), 3)
        self.assertIn(late.person_id, self._renewals().person_id)
        self.assertEqual(len(self._renewal_mails("signe@example.dz")), 1, "no second mail")

    def test_reminder_once_three_days_before(self):
        self._open()
        renewal = self._renewals()[0]
        Renewal = self.env["his.acad.renewal"].sudo()
        count = lambda: len(self._renewal_mails(renewal.person_id.email))  # noqa: E731
        before = count()
        Renewal._cron_his_acad_renewal_reminders(today=date(2027, 6, 16))
        self.assertEqual(count(), before, "too early")
        Renewal._cron_his_acad_renewal_reminders(today=date(2027, 6, 17))
        Renewal._cron_his_acad_renewal_reminders(today=date(2027, 6, 18))
        self.assertEqual(count(), before + 1, "one reminder, once")
        self.assertTrue(renewal.reminded)

    def test_answered_renewal_gets_no_reminder(self):
        self._open()
        renewal = self._renewals()[0]
        renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=date(2027, 6, 1))
        renewal.env["his.acad.renewal"]._cron_his_acad_renewal_reminders(today=date(2027, 6, 18))
        self.assertFalse(renewal.reminded)

    def test_answer_stores_wishes_ranked(self):
        self._open()
        renewal = self._renewals()[0]
        errors = renewal._his_portal_answer(
            {
                **profile(self.env),
                "continue_wish": "yes",
                "wishes": wishes(self.mod_b, self.mod_a),
                "daypart_ids": self.env["his.acad.daypart"].search([], limit=2).ids,
                "weekly_hours": 6,
                "comment": "Plutot le matin",
            },
            today=date(2027, 6, 1),
        )
        self.assertEqual(errors, [])
        self.assertEqual(renewal.state, "answered")
        self.assertEqual(renewal.wish_ids.sorted("sequence").module_id, self.mod_b | self.mod_a)
        self.assertEqual((renewal.weekly_hours, len(renewal.daypart_ids)), (6, 2))
        self.assertEqual(renewal.answered_on, date(2027, 6, 1))

    def test_answer_needs_choice_and_modules_when_continuing(self):
        self._open()
        renewal = self._renewals()[0]
        self.assertTrue(renewal._his_portal_answer({}, today=date(2027, 6, 1)))
        self.assertTrue(
            renewal._his_portal_answer(
                {**profile(self.env), "continue_wish": "yes", "weekly_hours": 4}, today=date(2027, 6, 1)
            )
        )
        self.assertEqual(renewal.state, "form_sent")

    def test_answer_refused_after_deadline_or_decision(self):
        self._open()
        renewal = self._renewals()[0]
        self.assertTrue(
            renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=date(2027, 6, 21))
        )
        self.assertEqual(renewal.state, "form_sent")
        renewal.state = "ended"
        self.assertTrue(
            renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=date(2027, 6, 1))
        )
        self.assertEqual(renewal.state, "ended")

    def test_renewal_changes_only_through_buttons(self):
        self._open()
        renewal = self._renewals()[0]
        for key in ("hr", "pedagogy"):
            with self.assertRaises(AccessError):
                renewal.with_user(self.users[key]).write({"state": "continue"})
        for key in ("finance", "quality", "director"):
            self.env.invalidate_all()
            with self.assertRaises(AccessError):
                renewal.with_user(self.users[key]).read(["state"])

    def test_wish_needs_exactly_one_owner(self):
        self._open()
        Wish = self.env["his.acad.wish"].sudo()
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            Wish.create({"module_id": self.mod_a.id})
        app = self.env["hr.applicant"].sudo().create({"partner_name": "x", "job_id": self.job.id})
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            Wish.create({"module_id": self.mod_a.id, "applicant_id": app.id, "renewal_id": self._renewals()[0].id})

    def test_programme_head_and_faculty_affairs_open_the_form(self):
        # review 7.3 I1: the form reads steps, remarks and wishes with the user's own rights
        self._open()
        renewal = self._renewals()[0]
        renewal._his_portal_answer(
            {**profile(self.env), "continue_wish": "yes", "wishes": wishes(self.mod_a), "weekly_hours": 4},
            today=date(2027, 6, 1),
        )
        self.env["his.acad.remark"].with_user(self.users["quality"]).create(
            {"person_id": renewal.person_id.id, "body": "r"}
        )
        spec = {
            "name": {},
            "his_step_ids": {"fields": {"display_name": {}}},
            "remark_ids": {"fields": {"body": {}}},
            "wish_ids": {"fields": {"module_id": {"fields": {"display_name": {}}}}},
        }
        for key in ("pedagogy", "hr"):
            self.env.invalidate_all()
            data = renewal.with_user(self.users[key]).web_read(spec)[0]
            self.assertEqual(len(data["remark_ids"]), 1, key)
            self.assertTrue(data["his_step_ids"], key)

    def test_no_answer_clears_modules_and_hours(self):
        # review 7.3 I2
        self._open()
        renewal = self._renewals()[0]
        renewal._his_portal_answer(
            {
                **profile(self.env),
                "continue_wish": "no",
                "wishes": wishes(self.mod_a),
                "weekly_hours": 5,
                "hours_unknown": True,
            },
            today=date(2027, 6, 1),
        )
        self.assertEqual((renewal.wish_ids, renewal.weekly_hours), (self.env["his.acad.wish"], 0))
        self.assertFalse(renewal.hours_unknown)

    def test_answer_keeps_the_module_details(self):
        self._open()
        renewal = self._renewals()[0]
        values = {
            **profile(self.env),
            "continue_wish": "yes",
            "wishes": wishes(self.mod_a, language="ar_en", years_taught=10),
        }
        today = date(2027, 6, 1)
        self.assertTrue(renewal._his_portal_answer(dict(values), today=today), "hours or can't say yet")
        self.assertTrue(
            renewal._his_portal_answer(
                {**values, "wishes": wishes(self.mod_a, language=False), "weekly_hours": 4}, today=today
            )
        )
        self.assertTrue(
            renewal._his_portal_answer(
                {**values, "wishes": wishes(self.mod_a, self.mod_a), "weekly_hours": 4}, today=today
            )
        )
        self.assertEqual(renewal.state, "form_sent")
        self.assertEqual(
            renewal._his_portal_answer({**values, "hours_unknown": True, "days_unknown": True}, today=today), []
        )
        self.assertEqual(
            (renewal.state, renewal.weekly_hours, renewal.hours_unknown, renewal.days_unknown),
            ("answered", 0, True, True),
        )
        self.assertEqual((renewal.wish_ids.language, renewal.wish_ids.years_taught), ("ar_en", 10))

    def test_open_refused_after_deadline(self):
        with self.assertRaises(UserError):
            self.semester.with_user(self.users["hr"]).with_context(
                his_acad_today=date(2027, 6, 21)
            ).action_his_open_renewal()

    def test_no_reminder_right_after_a_late_opening(self):
        self.semester.with_user(self.users["hr"]).with_context(
            his_acad_today=date(2027, 6, 18)
        ).action_his_open_renewal()
        renewal = self._renewals()[0]
        before = len(self._renewal_mails(renewal.person_id.email))
        self.env["his.acad.renewal"]._cron_his_acad_renewal_reminders(today=date(2027, 6, 19))
        self.assertEqual(len(self._renewal_mails(renewal.person_id.email)), before)

    def test_staff_who_teach_are_asked(self):
        person = (
            self.env["his.person"]
            .sudo()
            .create(
                {
                    "name": "Staff Enseignant",
                    "type_personne": "employe",
                    "email": "staff.t@example.dz",
                }
            )
        )
        employee = self.env["hr.employee"].sudo().create({"name": "Staff Enseignant", "person_id": person.id})
        sheet = (
            self.env["his.acad.sheet"]
            .sudo()
            .create(
                {
                    "person_id": person.id,
                    "semester_id": self.semester.id,
                    "line_ids": [
                        (0, 0, {"module_id": self.mod_a.id, "mode": "classroom", "hours_lecture": 1.5, "weeks": 12})
                    ],
                }
            )
        )
        sheet.state = "accepted"
        contract = self.env["his.acad.contract"].sudo()._his_from_lines(sheet.line_ids)
        contract.state = "signed"
        self._open()
        renewal = self._renewals().filtered(lambda r: r.person_id == person)
        self.assertEqual(renewal.employee_id, employee)

    def test_open_mails_in_teacher_language(self):
        if "fr_FR" not in dict(self.env["res.lang"].get_installed()):
            self.skipTest("French not installed")
        self.signed.person_id.partner_id.lang = "fr_FR"
        self._open()
        mail = self._renewal_mails("signe@example.dz")
        self.assertTrue(mail.subject.startswith("Enseigner à HIS"), mail.subject)
        self.assertIn("Bonjour", mail.body_html)


@tagged("post_install", "-at_install")
class TestRenewalPortal(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls.mine = cls._signed_teacher("Moi Enseignant", "moi@example.dz")
        cls.other = cls._signed_teacher("Autre Enseignant", "autre@example.dz")
        cls.semester.renewal_deadline = "2099-06-20"  # the portal compares with today
        cls.semester.sudo().action_his_open_renewal()
        Renewal = cls.env["his.acad.renewal"].sudo()
        cls.my_renewal = Renewal.search([("person_id", "=", cls.mine.person_id.id)])
        cls.other_renewal = Renewal.search([("person_id", "=", cls.other.person_id.id)])

    def _login(self):
        self.authenticate(self.mine.person_id.partner_id.user_ids.login, "Renew-Moi-2027")

    def _csrf(self, url):
        return re.search(r'name="csrf_token" value="([^"]+)"', self.url_open(url).text).group(1)

    def test_portal_answer_stores_wishes_ranked(self):
        self._login()
        todo = r'o_his_todo">(?:(?!</section>).)*/my/teaching/renewal/%d"' % self.my_renewal.id
        self.assertRegex(self.url_open("/my/teaching").text, re.compile(todo, re.S))
        url = f"/my/teaching/renewal/{self.my_renewal.id}"
        response = self.url_open(
            url,
            data={
                "csrf_token": self._csrf(url),
                "name_ar": "أستاذ البوابة",
                "phone": "0550000010",
                "grade": "MCB",
                "university_id": str(self.env.ref("his_hr_academic.university_002").id),
                "specialization": "Networks",
                "years_teaching": "4",
                "faculty_id": str(self.mod_a.faculty_id.id),
                "campus": "no",
                "continue_wish": "yes",
                "module_1": str(self.mod_b.id),
                "taught_1": "yes",
                "inspec_1": "no",
                "lang_1": "en",
                "years_1": "3",
                "module_2": str(self.mod_a.id),
                "taught_2": "no",
                "inspec_2": "yes",
                "lang_2": "fr",
                "years_2": "0",
                "weekly_hours": "",
                "hours_unknown": "on",
                "days_unknown": "on",
                "comment": "ok",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.my_renewal.state, "answered")
        self.assertNotRegex(self.url_open("/my/teaching").text, re.compile(todo, re.S), "answered: nothing left to do")
        self.assertEqual(self.my_renewal.wish_ids.sorted("sequence").module_id, self.mod_b | self.mod_a)
        first = self.my_renewal.wish_ids.sorted("sequence")[0]
        self.assertEqual(
            (first.taught_before, first.in_specialty, first.language, first.years_taught), ("yes", "no", "en", 3)
        )
        self.assertTrue(self.my_renewal.hours_unknown and self.my_renewal.days_unknown)
        self.assertEqual(
            (self.my_renewal.his_acad_name_ar, self.my_renewal.his_acad_grade, self.my_renewal.his_acad_years_teaching),
            ("أستاذ البوابة", "MCB", 4),
        )
        page = self.url_open(url).text
        self.assertRegex(page, r'name="hours_unknown"[^>]*checked')
        self.assertRegex(page, r'name="lang_1"')

    def test_renewal_opened_first_is_whole_in_the_teachers_language(self):
        # The link of the mail opens this page first: no language cookie yet.
        self.env["res.lang"]._activate_lang("fr_FR")
        modules = self.env["ir.module.module"].search([("name", "in", ["his_academic_base", "his_hr_academic"])])
        modules._update_translations(["fr_FR"])
        if "website" in self.env:
            self.env["website"].get_current_website().language_ids |= self.env.ref("base.lang_fr")
        self.mine.person_id.partner_id.user_ids.sudo().lang = "fr_FR"
        self._login()
        page = self.url_open(f"/my/teaching/renewal/{self.my_renewal.id}").text
        semester = self.my_renewal.next_semester_id
        self.assertIn(semester.with_context(lang="fr_FR").display_name, page)
        self.assertNotIn(semester.with_context(lang="en_US").display_name, page)

    def test_campus_questions_are_hidden_until_yes(self):
        # La regle CSS et ce qu'elle vise : renommer l'un sans l'autre remontrerait tout le bloc.
        group = self.env["his.academic.group"].create({"name": "L1-CMP-G1-FR", "semester_id": self.semester.id})
        self.env["his.academic.course"].create(
            {"semester_id": self.semester.id, "group_id": group.id, "module_id": self.mod_a.id, "mode": "digital"}
        )
        self._login()
        page = self.url_open(f"/my/teaching/renewal/{self.my_renewal.id}").text
        self.assertIn(".his-acad-block:not(:has(#campus_yes:checked)) .his-acad-campus { display: none; }", page)
        self.assertIn('id="campus_yes"', page)
        self.assertRegex(page, r'class="his-acad-block">\s*<h2>[^<]*</h2>(?s:.*?)<div class="his-acad-campus">')

    def _post(self, **values):
        """The form sent by the teacher; a digital course makes the Campus+ part appear."""
        self._login()
        url = f"/my/teaching/renewal/{self.my_renewal.id}"
        data = {k: v for k, v in profile(self.env).items() if v}
        return self.url_open(url, data={**data, "csrf_token": self._csrf(url), **values})

    def _online_module(self):
        module = self.env["his.academic.module"].create(
            {"code": "ONLP1", "name": "Online portal module", "faculty_id": self.mod_a.faculty_id.id}
        )
        group = self.env["his.academic.group"].create({"name": "L1-ONP-G1-FR", "semester_id": self.semester.id})
        self.env["his.academic.course"].create(
            {"semester_id": self.semester.id, "group_id": group.id, "module_id": module.id, "mode": "digital"}
        )
        return module

    def test_yes_opens_the_rest_and_nothing_hidden_blocks_sending(self):
        self._online_module()
        self._login()
        page = self.url_open(f"/my/teaching/renewal/{self.my_renewal.id}").text
        self.assertIn(".his-acad-renewal:not(:has(#cw_yes:checked)) .his-acad-continue { display: none; }", page)
        self.assertRegex(page, r'class="his-acad his-acad-renewal"')
        self.assertIn('id="cw_yes"', page)
        (hidden,) = html.fromstring(page).find_class("his-acad-continue")
        hidden = html.tostring(hidden, encoding="unicode", with_tail=False)
        for name in ("faculty_id", "module_1", "module_3", "daypart_ids", "days_unknown", "weekly_hours", "campus"):
            self.assertIn(f'name="{name}"', hidden)
        for name in ("phone", "continue_wish", "comment"):
            self.assertNotIn(f'name="{name}"', hidden)
        # Un champ cache que le navigateur refuse bloque l'envoi sans rien dire.
        self.assertNotRegex(hidden, r'required=|type="number"|type="email"|pattern=|\bmin=|\bmax=')

    def test_script_knows_the_department_of_each_module(self):
        self._login()
        page = self.url_open(f"/my/teaching/renewal/{self.my_renewal.id}").text
        self.assertRegex(page, r'src="/his_hr_academic/static/src/js/renewal_form\.js\?v=19\.[\d.]+"')
        self.assertRegex(page, rf'<optgroup[^>]*data-faculty="{self.mod_a.faculty_id.id}"')
        for hook in ("his-acad-modules", "his-acad-modules-emptied", "his-acad-wish"):
            self.assertRegex(page, rf'class="[^"]*\b{hook}\b[^-]')

    def _choices(self, page):
        """Whether choices 2 and 3 are open."""
        return ["open" in tag for tag in re.findall(r"<details[^>]*his-acad-more[^>]*>", page)]

    def test_second_and_third_choice_open_when_they_hold_something(self):
        self._login()
        url = f"/my/teaching/renewal/{self.my_renewal.id}"
        self.assertEqual(self._choices(self.url_open(url).text), [False, False])
        one = {"module_1": self.mod_a.id, "taught_1": "yes", "continue_wish": "yes"}
        self.assertEqual(self._choices(self._post(**one).text), [False, False], "an error, only the first is used")
        self.assertEqual(self._choices(self._post(**one, years_2="0").text), [True, False])
        self.assertEqual(self._choices(self._post(**one, module_3=self.mod_b.id).text), [True, True])

    def test_nothing_typed_is_lost_after_an_error(self):
        online = self._online_module()
        for hours in ("5.5", "abc", "50"):
            page = self._post(
                continue_wish="yes",
                weekly_hours=hours,
                module_1=self.mod_a.id,
                taught_2="yes",
                lang_2="fr_en",
                years_2="0",
                campus="yes",
                omodule_2=online.id,
                oinspec_1="no",
                comment="Le matin",
            )
            self.assertEqual(page.status_code, 200)
            self.assertIn("alert-danger", page.text)
            self.assertRegex(page.text, rf'name="weekly_hours"[^>]*value="{re.escape(hours)}"')
            self.assertRegex(page.text, r'name="taught_2" value="yes"[^>]*checked')
            self.assertRegex(page.text, r'(?s)name="lang_2".*?value="fr_en"[^>]*selected')
            self.assertRegex(page.text, r'name="oinspec_1" value="no"[^>]*checked')
            self.assertRegex(page.text, rf'(?s)id="omodule_2".*?value="{online.id}"[^>]*selected')
            self.assertIn("Le matin", page.text)
        self.assertEqual(self.my_renewal.state, "form_sent")

    def test_one_module_is_enough(self):
        page = self._post(
            continue_wish="yes",
            faculty_id=self.mod_a.faculty_id.id,
            weekly_hours="6",
            module_1=self.mod_a.id,
            taught_1="yes",
            inspec_1="yes",
            lang_1="fr",
            years_1="1",
        )
        self.assertNotIn("alert-danger", page.text)
        self.assertEqual((self.my_renewal.wish_ids.module_id, self.my_renewal.weekly_hours), (self.mod_a, 6))

    def test_the_page_stores_what_the_same_choices_always_stored(self):
        online = self._online_module()
        tool = self.env.ref("his_hr_academic.tool_quiz")
        campus = {
            "campus": "yes",
            "flipped_level": "good",
            "flipped_definition": "Course before class",
            "redesigned": "no",
            "concerns": "Network",
            "handling": "Videos",
            "recorded_before": "yes",
            "recording_ok": "yes",
            "level_ar": "fluent",
            "level_fr": "basic",
            "level_en": "basic",
        }
        part = self.env["his.acad.daypart"].search([], limit=1)
        answer = {
            **profile(self.env),
            **campus,
            "faculty_id": self.mod_a.faculty_id.id,
            "continue_wish": "yes",
            "weekly_hours": 6,
            "comment": "ok",
        }
        details = {"taught": "yes", "inspec": "yes", "lang": "fr", "years": "1"}
        posted = {k: v for k, v in answer.items() if v}
        for prefix, rank, module in (("", 1, self.mod_b), ("", 2, self.mod_a), ("o", 1, online)):
            posted[f"{prefix}module_{rank}"] = module.id
            posted.update({f"{prefix}{key}_{rank}": value for key, value in details.items()})
        self._post(**posted, daypart_ids=part.id, tool_ids=tool.id)
        errors = self.other_renewal._his_portal_answer(
            {
                **answer,
                "wishes": wishes(self.mod_b, self.mod_a),
                "online_wishes": wishes(online),
                "daypart_ids": part.ids,
                "tool_ids": tool.ids,
            }
        )
        self.assertEqual(errors, [])
        self.assertEqual(self.my_renewal._his_survey_values(), self.other_renewal._his_survey_values())
        mine, other = self.my_renewal._his_sheet_row(), self.other_renewal._his_sheet_row()
        self.assertEqual(len(mine), 125)
        # A : l'heure ; C et D : le nom et l'adresse de chacun.
        self.assertEqual(mine[1:2] + mine[4:], other[1:2] + other[4:])

    def test_faculty_affairs_fill_in_for_a_teacher(self):
        # L'enseignant apporte sa reponse sur papier : les Affaires professorales la saisissent, a leur nom.
        clerk = self.users["hr"]
        clerk.password = password = f"Clerk-Renew-{clerk.id}"
        action = self.my_renewal.with_user(clerk).action_his_answer_for()
        self.assertEqual(action["url"], f"/my/teaching/renewal/{self.my_renewal.id}")
        self.authenticate(clerk.login, password)
        page = self.url_open(action["url"])
        self.assertEqual(page.status_code, 200)
        self.assertIn("Moi Enseignant", page.text)
        values = {k: v for k, v in profile(self.env).items() if k not in ("faculty_id",)}
        self.url_open(
            action["url"],
            data={**values, "csrf_token": self._csrf(action["url"]), "continue_wish": "no"},
        )
        self.assertEqual((self.my_renewal.state, self.my_renewal.continue_wish), ("answered", "no"))
        step = self.my_renewal.his_step_ids.filtered(lambda s: s.step == "Survey answered")
        self.assertEqual(step.user_id, clerk)
        self.assertIn("for the teacher", step.reason or "")

    def test_only_faculty_affairs_fill_in_for_a_teacher(self):
        head = self.users["pedagogy"]
        head.password = password = f"Head-Renew-{head.id}"
        with self.assertRaises(AccessError):
            self.my_renewal.with_user(head).action_his_answer_for()
        self.authenticate(head.login, password)
        self.assertEqual(self.url_open(f"/my/teaching/renewal/{self.my_renewal.id}").status_code, 404)

    def test_teacher_answer_is_not_marked_as_filled_in(self):
        self._login()
        url = f"/my/teaching/renewal/{self.my_renewal.id}"
        self.url_open(url, data={**profile(self.env), "csrf_token": self._csrf(url), "continue_wish": "no"})
        step = self.my_renewal.his_step_ids.filtered(lambda s: s.step == "Survey answered")
        self.assertFalse(step.reason)

    def test_portal_renewal_of_another_teacher_is_404(self):
        self._login()
        url = f"/my/teaching/renewal/{self.other_renewal.id}"
        self.assertEqual(self.url_open(url).status_code, 404)
        csrf = self._csrf(f"/my/teaching/renewal/{self.my_renewal.id}")
        response = self.url_open(url, data={"csrf_token": csrf, "continue_wish": "no"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.other_renewal.state, "form_sent")


@tagged("post_install", "-at_install")
class TestTeacherLanding(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase, HttpCase):
    """A teacher logs in to their teaching space, and the home tile shows a renewal to answer."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls.semester.renewal_deadline = "2099-06-20"
        # A teacher whose only open item is the renewal (no sheet or contract shown).
        cls.person = (
            cls.env["his.person"]
            .sudo()
            .create({"name": "Seul Renouvellement", "type_personne": "enseignant", "email": "seul@example.dz"})
        )
        cls.user = (
            cls.env["res.users"]
            .sudo()
            .with_context(no_reset_password=True)
            .create(
                {
                    "login": "seul@example.dz",
                    "password": "Seul-Renew-2027",
                    "partner_id": cls.person.partner_id.id,
                    "group_ids": [(6, 0, cls.env.ref("base.group_portal").ids)],
                }
            )
        )
        cls.user.his_password_temporary = False  # a teacher who chose their own password
        cls.env["his.acad.renewal"].sudo().create(
            {"person_id": cls.person.id, "semester_id": cls.semester.id, "next_semester_id": cls.next_semester.id}
        )

    def _lands(self, start="/web/login"):
        """Where the teacher is sent after logging in from the page `start`."""
        page = self.url_open(start)
        fields = dict(re.findall(r'name="(csrf_token|redirect)"[^>]*? value="([^"]*)"', page.text))
        response = self.url_open(
            "/web/login",
            data={"login": "seul@example.dz", "password": "Seul-Renew-2027", **fields},
            allow_redirects=False,
        )
        self.assertIn(response.status_code, (302, 303))
        return response.headers["Location"]

    def test_teacher_login_lands_on_teaching(self):
        self.assertTrue(self._lands().endswith("/my/teaching"))

    def test_teacher_login_from_the_account_page_lands_on_teaching_too(self):
        # Odoo envoie se connecter avec redirect=/my? (le point d'interrogation compris).
        for start in ("/my", "/my/home"):
            self.authenticate(None, None)
            self.assertTrue(self._lands(start).endswith("/my/teaching"), start)

    def test_teacher_login_keeps_a_precise_destination(self):
        url = "/my/teaching/renewal/%d" % self.env["his.acad.renewal"].search([("person_id", "=", self.person.id)]).id
        for start in (url, "/my/security"):
            self.authenticate(None, None)
            self.assertTrue(self._lands(start).rstrip("?").endswith(start), start)

    def test_teacher_already_logged_in_skips_the_login_page(self):
        # Le lien du message, touche une deuxieme fois.
        self.authenticate("seul@example.dz", "Seul-Renew-2027")
        for link in (
            "/web/login",
            "/web/login?login=seul@example.dz",
            "/web/login?login=%20Seul@Example.dz",
            "/web/login?login=seul@example.dz&redirect=/my/teaching",
        ):
            response = self.url_open(link, allow_redirects=False)
            self.assertIn(response.status_code, (302, 303), link)
            self.assertTrue(response.headers["Location"].endswith("/my/teaching"), link)

    def test_login_link_of_somebody_else_shows_the_form(self):
        # Un ordinateur partage : le lien d'un autre enseignant ne doit pas ouvrir l'espace du premier.
        self.authenticate("seul@example.dz", "Seul-Renew-2027")
        for link in ("/web/login?login=autre@example.dz", "/web/login?login=autre@example.dz&redirect=/my/teaching"):
            response = self.url_open(link, allow_redirects=False)
            self.assertEqual(response.status_code, 200, link)
            self.assertIn('name="password"', response.text)

    def test_login_page_unchanged_for_the_others(self):
        self.assertEqual(self.url_open("/web/login", allow_redirects=False).status_code, 200)
        user = self.users["hr"]
        user.password = password = f"Clerk-Login-{user.id}"
        self.authenticate(user.login, password)
        self.assertEqual(self.url_open("/web/login", allow_redirects=False).status_code, 200)

    def test_the_account_page_stays_open_to_a_teacher(self):
        self.authenticate("seul@example.dz", "Seul-Renew-2027")
        response = self.url_open("/my/home", allow_redirects=False)
        self.assertEqual(response.status_code, 200)
        self.assertRegex(self.url_open("/my/teaching").text, r'href="/my/home"')

    def test_student_login_keeps_the_account_page(self):
        student = (
            self.env["his.person"]
            .sudo()
            .create({"name": "Un Etudiant", "type_personne": "etudiant", "email": "etu@example.dz"})
        )
        self.env["res.users"].sudo().with_context(no_reset_password=True).create(
            {
                "login": "etu@example.dz",
                "password": "Etu-Portal-2027",
                "partner_id": student.partner_id.id,
                "group_ids": [(6, 0, self.env.ref("base.group_portal").ids)],
            }
        )
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.url_open("/web/login").text).group(1)
        response = self.url_open(
            "/web/login",
            data={"login": "etu@example.dz", "password": "Etu-Portal-2027", "csrf_token": csrf},
            allow_redirects=False,
        )
        self.assertTrue(response.headers["Location"].endswith("/my"), response.headers["Location"])

    def test_home_tile_counts_the_renewal(self):
        self.authenticate("seul@example.dz", "Seul-Renew-2027")
        result = self.make_jsonrpc_request("/my/counters", {"counters": ["teaching_count"]})
        self.assertEqual(result["teaching_count"], 1)
