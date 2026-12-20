from datetime import date

from odoo.tests import tagged

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin
from .test_renewal import RenewalMixin, profile, wishes

TODAY = date(2027, 6, 1)


@tagged("post_install", "-at_install")
class TestRenewalProfile(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase):
    """The renewal survey asks the whole Google Form: profile always, department and Campus+ on yes."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls._signed_teacher("Profil Enseignant", "profil@example.dz")
        sem = cls.env["his.academic.semester"].create(
            {"academic_year": "2098-2099", "season": "spring", "date_start": "2099-02-01", "date_end": "2099-06-30"}
        )
        group = cls.env["his.academic.group"].create({"name": "L2-MI-G9-FR", "semester_id": sem.id})
        cls.online = cls.env["his.academic.module"].create(
            {"code": "ONLR1", "name": "Online renewal module", "faculty_id": cls.mod_a.faculty_id.id}
        )
        cls.env["his.academic.course"].create(
            {"semester_id": sem.id, "group_id": group.id, "module_id": cls.online.id, "mode": "digital"}
        )
        cls.tool = cls.env.ref("his_hr_academic.tool_quiz")

    def _renewal(self):
        self._open()
        return self._renewals()[0]

    def _yes(self, **kw):
        return {
            **profile(self.env),
            "continue_wish": "yes",
            "wishes": wishes(self.mod_a),
            "weekly_hours": 6,
            "faculty_id": self.mod_a.faculty_id.id,
            **kw,
        }

    def _campus(self):
        return {
            "campus": "yes",
            "online_wishes": wishes(self.online, language="en"),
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
            "tool_ids": [self.tool.id],
        }

    def test_profile_required_even_for_no(self):
        renewal = self._renewal()
        self.assertTrue(renewal._his_portal_answer({"continue_wish": "no"}, today=TODAY))
        self.assertTrue(
            renewal._his_portal_answer({**profile(self.env, name_ar=""), "continue_wish": "no"}, today=TODAY)
        )
        self.assertTrue(renewal._his_portal_answer({**profile(self.env, phone=""), "continue_wish": "no"}, today=TODAY))
        self.assertTrue(
            renewal._his_portal_answer({**profile(self.env, grade="XYZ"), "continue_wish": "no"}, today=TODAY)
        )
        self.assertEqual(renewal.state, "form_sent")
        self.assertEqual(renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=TODAY), [])
        self.assertEqual(
            (renewal.his_acad_name_ar, renewal.his_acad_phone, renewal.his_acad_grade),
            ("أستاذ التجديد", "0550000009", "MCA"),
        )
        self.assertFalse(renewal.faculty_id, "the department is asked on yes only")
        self.assertTrue(renewal.answered_at)

    def test_yes_needs_department_and_campus_part(self):
        renewal = self._renewal()
        self.assertTrue(renewal._his_portal_answer(self._yes(faculty_id=False), today=TODAY))
        self.assertTrue(renewal._his_portal_answer(self._yes(campus=False), today=TODAY), "online modules exist")
        self.assertTrue(renewal._his_portal_answer(self._yes(campus="yes"), today=TODAY), "yes without answers")
        self.assertEqual(renewal.state, "form_sent")

    def test_full_yes_stores_profile_and_campus(self):
        renewal = self._renewal()
        self.assertEqual(renewal._his_portal_answer(self._yes(**self._campus()), today=TODAY), [])
        self.assertEqual(renewal.faculty_id, self.mod_a.faculty_id)
        self.assertEqual(renewal.online_wish_ids.module_id, self.online)
        self.assertEqual(renewal.wish_ids.filtered(lambda w: not w.online).module_id, self.mod_a)
        self.assertEqual((renewal.his_acad_campus, renewal.his_acad_tool_ids), ("yes", self.tool))
        # A later "no" clears what only a "yes" asks.
        self.assertEqual(renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=TODAY), [])
        self.assertFalse(
            renewal.wish_ids or renewal.faculty_id or renewal.his_acad_tool_ids or renewal.his_acad_flipped_level
        )

    def test_survey_prefilled_from_the_person_and_application(self):
        renewal = self._renewal()
        person = renewal.person_id.sudo()
        person.write({"nom_arabe": "اسم من الملف", "phone": "0551112233", "rang_academique": "MCB"})
        values = renewal._his_survey_values()
        self.assertEqual((values["name_ar"], values["phone"], values["grade"]), ("اسم من الملف", "0551112233", "MCB"))
        job = self.env["hr.job"].create({"name": "Call (prefill test)", "his_academic": True})
        app = (
            self.env["hr.applicant"]
            .sudo()
            .create({"partner_name": person.name, "email_from": "prefill@example.dz", "job_id": job.id})
        )
        app.write(
            {
                "his_staff_person_id": person.id,
                "his_acad_university_id": self.env.ref("his_hr_academic.university_003").id,
                "his_acad_specialization": "Graph theory",
                "his_acad_years_teaching": 11,
            }
        )
        values = renewal._his_survey_values()
        self.assertEqual(values["university_id"], self.env.ref("his_hr_academic.university_003").id)
        self.assertEqual((values["specialization"], values["years_teaching"]), ("Graph theory", 11))
        # Once answered, the survey shows the answer.
        renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=TODAY)
        self.assertEqual(renewal._his_survey_values()["name_ar"], "أستاذ التجديد")
