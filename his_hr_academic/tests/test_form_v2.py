from odoo.tests import tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisAcadCase
from .test_application import AppMixin


def wish(module, **kw):
    return {
        "module_id": module.id,
        "taught_before": "yes",
        "in_specialty": "no",
        "language": "fr",
        "years_taught": 2,
        **kw,
    }


@tagged("post_install", "-at_install")
class TestWishClean(AppMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._acad_setup()

    def test_wish_clean(self):
        Wish = self.env["his.acad.wish"]
        m = self.modules
        lines = Wish._his_clean([wish(m[1], language="ar_en"), wish(m[0], taught_before="no", years_taught=10)], 3)
        self.assertEqual([vals["sequence"] for _c, _i, vals in lines], [1, 2])
        self.assertEqual(lines[0][2]["module_id"], m[1].id)
        self.assertEqual(
            {k: lines[1][2][k] for k in ("taught_before", "in_specialty", "language", "years_taught", "online")},
            {"taught_before": "no", "in_specialty": "no", "language": "fr", "years_taught": 10, "online": False},
        )
        self.assertTrue(Wish._his_clean([wish(m[0])], 2, online=True)[0][2]["online"])
        bad = {
            "empty": [],
            "too many": [wish(x) for x in m[:4]],
            "duplicate": [wish(m[0]), wish(m[0])],
            "years": [wish(m[0], years_taught=11)],
            "no years": [wish(m[0], years_taught=None)],
            "language": [wish(m[0], language="xx")],
            "taught": [wish(m[0], taught_before=False)],
            "specialty": [wish(m[0], in_specialty="maybe")],
            "unknown module": [{**wish(m[0]), "module_id": 999999}],
        }
        for name, wishes in bad.items():
            with self.subTest(name):
                self.assertIsNone(Wish._his_clean(wishes, 3))
        m[0].active = False
        self.assertIsNone(Wish._his_clean([wish(m[0])], 3))


@tagged("post_install", "-at_install")
class TestApplicantV2(AppMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._acad_setup()
        env = cls.env
        cls.university = env.ref("his_hr_academic.university_001")
        cls.tool = env.ref("his_hr_academic.tool_lms")
        sem = env["his.academic.semester"].create(
            {"academic_year": "2098-2099", "season": "spring", "date_start": "2099-02-01", "date_end": "2099-06-30"}
        )
        group = env["his.academic.group"].create({"name": "V2-TEST-G1", "semester_id": sem.id})
        cls.online_module = env["his.academic.module"].create(
            {"code": "ONL10N", "name": "Online module", "faculty_id": cls.faculty.id}
        )
        env["his.academic.course"].create(
            {"semester_id": sem.id, "group_id": group.id, "module_id": cls.online_module.id, "mode": "digital"}
        )

    def _campus(self, **kw):
        vals = dict(
            campus="yes",
            online_wishes=[wish(self.online_module, language="en")],
            flipped_level="limited",
            flipped_definition="Lessons at home, practice in class",
            redesigned="yes",
            concerns="Bandwidth",
            handling="Offline videos",
            recorded_before="no",
            recording_ok="yes",
            level_ar="fluent",
            level_fr="conversational",
            level_en="basic",
            tool_ids=[self.tool.id],
        )
        vals.update(kw)
        return self._values(**vals)

    def test_full_submission_stores_the_v2_answers(self):
        app = self._app()
        self.assertEqual(app._his_acad_submit_form(self._campus()), [])
        self.assertEqual(app.his_acad_state, "in_pool")
        self.assertEqual(
            (
                app.his_acad_name_ar,
                app.his_acad_university_id,
                app.his_acad_specialization,
                app.his_acad_years_teaching,
            ),
            ("أمينة أستاذة", self.university, "Algebra", 7),
        )
        classroom = app.his_acad_wish_ids.filtered(lambda w: not w.online).sorted("sequence")
        self.assertEqual(classroom.module_id, self.modules[:3])
        self.assertEqual(set(classroom.mapped("language")), {"fr"})
        self.assertEqual(app.his_acad_online_wish_ids.module_id, self.online_module)
        # HR list: classroom choices first, in rank order, then the online ones (as read back by a screen).
        self.env.invalidate_all()
        self.assertEqual(app.his_acad_wish_ids.module_id.ids, [*self.modules[:3].ids, self.online_module.id])
        self.assertEqual(
            (app.his_acad_campus, app.his_acad_flipped_level, app.his_acad_recording_ok, app.his_acad_tool_ids),
            ("yes", "limited", "yes", self.tool),
        )

    def test_languages_come_from_the_wishes(self):
        app = self._app()
        wishes = [wish(self.modules[0], language="ar_en"), wish(self.modules[1], language="fr")]
        self.assertEqual(app._his_acad_submit_form(self._values(wishes=wishes, campus="no")), [])
        self.assertTrue(app.his_acad_teach_ar and app.his_acad_teach_fr and app.his_acad_teach_en)
        app2 = self._app(email="other@example.dz")
        app2._his_acad_submit_form(self._values(wishes=[wish(self.modules[0], language="ar")], campus="no"))
        self.assertEqual((app2.his_acad_teach_ar, app2.his_acad_teach_fr, app2.his_acad_teach_en), (True, False, False))

    def test_cant_say_yet(self):
        app = self._app()
        self.assertEqual(
            app._his_acad_submit_form(self._values(hours="unknown", daypart_ids=[], days_unknown=True, campus="no")), []
        )
        self.assertEqual((app.his_acad_weekly_hours, app.his_acad_days_unknown), ("unknown", True))
        self.assertIn("dayparts", self._app(email="b@example.dz")._his_acad_submit_form(self._values(daypart_ids=[])))

    def test_each_new_answer_is_required(self):
        cases = {
            "name_ar": {"name_ar": "  "},
            "phone": {"phone": ""},
            "university": {"university_id": 0, "university_other": ""},
            "specialization": {"specialization": ""},
            "years": {"years_teaching": None},
            "modules": {"wishes": [wish(self.modules[0], language=False)]},
        }
        for key, change in cases.items():
            with self.subTest(key):
                app = self._app(email=f"{key}@example.dz")
                self.assertEqual(app._his_acad_submit_form(self._values(campus="no", **change)), [key])
                self.assertEqual(app.his_acad_state, "form_sent")
        self.assertEqual(
            self._app(email="y@example.dz")._his_acad_submit_form(self._values(campus="no", years_teaching=61)),
            ["years"],
        )

    def test_other_university(self):
        app = self._app()
        vals = self._values(campus="no", university_id=0, university_other="Université de Lyon")
        self.assertEqual(app._his_acad_submit_form(vals), [])
        self.assertEqual((app.his_acad_university_id.id, app.his_acad_university_other), (False, "Université de Lyon"))
        app._his_acad_submit_form(self._values(campus="no", university_other="ignored"))
        self.assertEqual((app.his_acad_university_id, app.his_acad_university_other), (self.university, False))

    def test_campus_no_stores_nothing(self):
        app = self._app()
        self.assertEqual(app._his_acad_submit_form(self._campus(campus="no")), [])
        self.assertFalse(app.his_acad_online_wish_ids or app.his_acad_tool_ids or app.his_acad_flipped_level)
        self.assertEqual(app.his_acad_campus, "no")

    def test_campus_errors(self):
        cases = {
            "unanswered": {"campus": False},
            "yes without answers": {"campus": "yes", "online_wishes": [], "tool_ids": []},
            "not an online module": {"online_wishes": [wish(self.modules[5])]},
            "same module twice": {
                "wishes": [wish(self.online_module)],
                "online_wishes": [wish(self.online_module)],
            },
            "no tool": {"tool_ids": []},
            "no level": {"level_fr": False},
            "no definition": {"flipped_definition": " "},
        }
        for name, change in cases.items():
            with self.subTest(name):
                app = self._app(email=f"c{len(name)}@example.dz")
                vals = self._campus()
                vals.update(change)
                self.assertEqual(app._his_acad_submit_form(vals), ["campus"])

    def test_languages_include_the_online_wishes(self):
        app = self._app()
        self.assertEqual(app._his_acad_submit_form(self._campus()), [])
        # classroom in French, online in English
        self.assertEqual((app.his_acad_teach_ar, app.his_acad_teach_fr, app.his_acad_teach_en), (False, True, True))

    def test_archived_online_courses_do_not_ask_campus_on_the_personal_link(self):
        # The personal link reads the applicant with active_test=False: archived courses must not count.
        self.env["his.academic.course"].search([("mode", "in", ("digital", "flipped"))]).active = False
        app = self._app().with_context(active_test=False)
        self.assertEqual(app._his_acad_submit_form(self._values(campus=False)), [])

    def test_used_university_cannot_be_deleted(self):
        app = self._app()
        app._his_acad_submit_form(self._values())
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self.university.unlink()
        self.assertEqual(app.his_acad_university_id, self.university)

    def test_campus_not_asked_without_online_modules(self):
        self.env["his.academic.course"].search([("mode", "in", ("digital", "flipped"))]).active = False
        app = self._app()
        self.assertFalse(app._his_acad_online_modules())
        self.assertEqual(app._his_acad_submit_form(self._values(campus=False)), [])
