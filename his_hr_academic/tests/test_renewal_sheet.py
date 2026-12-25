from datetime import date

from odoo.exceptions import AccessError, ValidationError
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
        # HIS's own record of the home university comes after the teacher's word.
        person.his_acad_university_id = self.env.ref("his_hr_academic.university_004")
        self.assertEqual(
            renewal._his_survey_values()["university_id"], self.env.ref("his_hr_academic.university_003").id
        )
        # Once answered, the survey shows the answer.
        renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=TODAY)
        self.assertEqual(renewal._his_survey_values()["name_ar"], "أستاذ التجديد")

    def test_home_university_from_the_first_source_that_has_one(self):
        renewal = self._renewal()
        person = renewal.person_id.sudo()

        def known():
            values = renewal._his_survey_values()
            return values["university_id"], values["university_other"]

        self.assertEqual(known(), (False, ""))
        listed, loaded = (self.env.ref(f"his_hr_academic.university_00{i}") for i in (5, 6))
        person.his_acad_university_id = loaded
        self.assertEqual(known(), (loaded.id, ""))
        earlier = self.env["his.academic.semester"].create(
            {"academic_year": "2025-2026", "season": "fall", "date_start": "2025-10-01", "date_end": "2026-01-31"}
        )
        previous = renewal.create(
            {
                "person_id": person.id,
                "semester_id": earlier.id,
                "next_semester_id": self.semester.id,
                "his_acad_university_id": listed.id,
            }
        )
        self.assertEqual(known(), (loaded.id, ""), "not answered: not the teacher's word")
        previous.answered_at = "2026-01-10 10:00:00"
        self.assertEqual(known(), (listed.id, ""))
        listed.active = False
        self.assertEqual(known(), (loaded.id, ""), "an archived university is not proposed")
        previous.write({"his_acad_university_id": False, "his_acad_university_other": "Elsewhere"})
        self.assertEqual(known(), (False, "Elsewhere"))
        loaded.active = False
        previous.answered_at = False
        self.assertEqual(known(), (False, ""))


def col(letters):
    """Index of a sheet column (A = 0)."""
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


@tagged("post_install", "-at_install")
class TestRenewalSheetRow(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase):
    """The row Odoo builds for the tab 'SPRING 27 I RENEW ENGAGEMENT (Form)' (spec table)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls._signed_teacher("Ligne Enseignant", "ligne@example.dz")
        env = cls.env
        Faculty = env["his.faculty"].with_context(active_test=False)
        cls.st = Faculty.search([("code", "=", "ST")], limit=1) or Faculty.create({"code": "ST", "name": "ST"})
        sem = env["his.academic.semester"].create(
            {"academic_year": "2098-2099", "season": "spring", "date_start": "2099-02-01", "date_end": "2099-06-30"}
        )
        Group = env["his.academic.group"]
        cls.mod_st = env["his.academic.module"].create(
            {"code": "STX1", "name": "Signal theory", "faculty_id": cls.st.id}
        )
        cls.online = env["his.academic.module"].create({"code": "ONX1", "name": "Rédaction", "faculty_id": cls.mi.id})
        for module, group, mode in (
            (cls.mod_a, "L3-SI-G1-FR", "classroom"),
            (cls.mod_eco, "M1-ECO-G1-AR", "classroom"),
            (cls.online, "L2-MI-G1-FR", "digital"),
        ):
            env["his.academic.course"].create(
                {
                    "semester_id": sem.id,
                    "group_id": Group.create({"name": group, "semester_id": sem.id}).id,
                    "module_id": module.id,
                    "mode": mode,
                }
            )
        parts = env["his.acad.daypart"].search([("weekday", "in", ("sat", "sun"))])
        cls.parts = parts
        cls.tools = env.ref("his_hr_academic.tool_quiz") | env.ref("his_hr_academic.tool_lms")

    def _answer(self, **kw):
        self._open()
        renewal = self._renewals()[0]
        values = {
            **profile(self.env),
            "continue_wish": "yes",
            "faculty_id": self.mi.id,
            "wishes": wishes(self.mod_a, taught_before="yes", in_specialty="no", language="fr_en", years_taught=10)
            + wishes(self.mod_b, taught_before="no", in_specialty="yes", language="en", years_taught=0)
            + wishes(self.mod_eco, language="ar", years_taught=3),
            "weekly_hours": 6,
            "daypart_ids": self.parts.ids,
            **kw,
        }
        self.assertEqual(renewal._his_portal_answer(values, today=TODAY), [])
        return renewal

    def _campus(self):
        return {
            "campus": "yes",
            "online_wishes": wishes(self.online, taught_before="no", in_specialty="yes", years_taught=2),
            "flipped_level": "good",
            "flipped_definition": "Course before class",
            "redesigned": "no",
            "concerns": "Network",
            "handling": "Videos",
            "recorded_before": "yes",
            "recording_ok": "yes",
            "level_ar": "fluent",
            "level_fr": "basic",
            "level_en": "unspecified",
            "tool_ids": self.tools.ids,
        }

    def test_full_yes_row(self):
        renewal = self._answer(**self._campus())
        row = renewal._his_sheet_row()
        self.assertEqual(len(row), 125)
        self.assertRegex(row[col("A")], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
        person = renewal.person_id.sudo()
        expected = {
            "B": "'أستاذ التجديد",  # typed by the teacher: always plain text
            "C": person.name,
            "D": person.email,
            "E": "'0550000009",  # a leading zero kept: Sheets would read a number
            "F": 'استاذ محاضر "أ" (MCA)',
            "G": self.env.ref("his_hr_academic.university_001").name,
            "I": "'Algebra",
            "J": "6",
            "K": "نعم، يمكنني الالتزام لسداسي آخر",
            "L": "6",
            "M": "السبت, الأحد",
            "N": "MI قسم رياضيات وإعلام آلي (فرنسي و انجليزي)",
            # MI: two wishes, in rank order; the level comes from the module's course group
            "O": f"L3-{self.mod_a.name}",
            "P": "نعم",
            "S": "أكثر من 10 سنوات",
            "Q": "لا",
            "R": "اللغة الفرنسية و الانجليزية معا",
            "T": self.mod_b.name,
            "U": "لا",
            "X": "0",
            "V": "نعم",
            "W": "اللغة الانجليزية",
            "Y": "",
            # SEGC wish goes to the SEGC block
            "AP": f"M1-{self.mod_eco.name}",
            "AQ": "نعم",
            "AT": "3",
            "AR": "نعم",
            "AS": "اللغة العربية",
            # Campus+
            "CC": "نعم",
            "CD": "MI قسم رياضيات وإعلام آلي (فرنسي و انجليزي)",
            "CE": f"L2-{self.online.name}",
            "CF": "لا",
            "CG": "نعم",
            "CH": "2",
            "CI": "",
            "DK": "لدي معرفة جيدة",
            "DL": "'Course before class",
            "DM": "لا",
            "DN": "'Network",
            "DO": "'Videos",
            "DP": "نعم",
            "DQ": "نعم",
            "DR": "بطلاقة",
            "DS": "أساسي",
            "DT": "غيرر محدد",
            "DU": "LEARNING MANAGEMENT SYSTEMS (MOODLE), INTERACTIVE QUIZZES (KAHOOT / QUIZIZZ/ BLOOKET)",
        }
        for letters, value in expected.items():
            with self.subTest(column=letters):
                self.assertEqual(row[col(letters)], value)
        filled = {i for i, v in enumerate(row) if v}
        self.assertEqual(filled - {col(c) for c in expected} - {col("A")}, set(), "nothing outside the map")

    def test_typed_text_never_becomes_a_formula(self):
        renewal = self._answer(
            name_ar='=HYPERLINK("http://x","y")', specialization="+33 maths", university_id=0, university_other="@uni"
        )
        row = renewal._his_sheet_row()
        self.assertEqual(row[col("B")], '\'=HYPERLINK("http://x","y")')
        self.assertEqual((row[col("I")], row[col("H")]), ("'+33 maths", "'@uni"))
        renewal = self._answer(specialization="50%", university_other="TRUE", university_id=0)
        row = renewal._his_sheet_row()
        self.assertEqual((row[col("I")], row[col("H")]), ("'50%", "'TRUE"), "typed text is never coerced")
        self.assertEqual(row[col("L")], "6", "plain numbers stay numbers")

    def test_row_does_not_depend_on_the_teacher_language(self):
        self.env["res.lang"]._activate_lang("fr_FR")
        renewal = self._answer()
        self.mod_a.with_context(lang="fr_FR").name = "Nom traduit"
        self.assertEqual(
            renewal.with_context(lang="fr_FR")._his_sheet_row()[col("O")],
            renewal.with_context(lang="en_US")._his_sheet_row()[col("O")],
        )

    def test_no_row_has_the_profile_only(self):
        renewal = self._answer(continue_wish="no")
        row = renewal._his_sheet_row()
        self.assertEqual(row[col("K")], "عفوا، لا يمكنني الالتزام في هذا السداسي")
        self.assertEqual({i for i, v in enumerate(row) if v}, {col(c) for c in "ABCDEFGIJK"})

    def test_cant_say_yet_and_other_values(self):
        renewal = self._answer(
            hours_unknown=True,
            daypart_ids=[],
            days_unknown=True,
            years_teaching=0,
            university_id=0,
            university_other="Université de Lyon",
            grade="VAC",
            wishes=wishes(self.mod_st),
        )
        row = renewal._his_sheet_row()
        self.assertEqual(row[col("L")], "لا أستطيع تحديد ذلك في الوقت الحالي")
        self.assertEqual(row[col("M")], "لا أستطيع تحديد اليوم، فالأمر متعلق ببرنامجي الزمني في الجامعة الأصلية")
        self.assertEqual(row[col("J")], "لاتوجد لدي خبرة في التعليم")
        self.assertEqual(row[col("H")], "'Université de Lyon")
        self.assertEqual(row[col("F")], "أستاذ معيد / مستخلف / متربص / مؤقت")
        # ST block, no language column for ST; a module without course is written by its name
        self.assertEqual(
            (row[col("AD")], row[col("AE")], row[col("AG")], row[col("AF")]), (self.mod_st.name, "نعم", "1", "نعم")
        )


TAB = "SPRING 27 I RENEW ENGAGEMENT (Form)"


@tagged("post_install", "-at_install")
class TestRenewalSheetQueue(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase):
    """Each saved answer queues its row for n8n W7 (pending / confirm)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls._signed_teacher("File Enseignant", "file@example.dz")
        cls.next_semester.his_acad_renewal_tab = TAB

    def _no(self, renewal):
        self.assertEqual(renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=TODAY), [])

    def _rows(self, renewal):
        return self.env["his.acad.sheet.row"].sudo().search([("renewal_id", "=", renewal.id)], order="id")

    def test_answer_queues_one_row_and_a_new_answer_supersedes_it(self):
        self._open()
        renewal = self._renewals()[0]
        self._no(renewal)
        first = self._rows(renewal)
        self.assertEqual((len(first), first.state, first.tab), (1, "pending", TAB))
        self.assertEqual(first.values, renewal._his_sheet_row())
        self._no(renewal)
        rows = self._rows(renewal)
        self.assertEqual(rows.mapped("state"), ["superseded", "pending"])

    def test_serial_matches_cell_a_in_algiers_time(self):
        self._open()
        renewal = self._renewals()[0]
        self._no(renewal)
        renewal.sudo().answered_at = "2026-12-20 11:00:00"  # UTC = 12:00 in Algiers
        row = self.env["his.acad.sheet.row"]._his_queue(renewal)
        self.assertEqual((row.serial, row.values[0]), (46376.5, "2026-12-20 12:00:00"))

    def test_teacher_does_not_follow_the_queue_line(self):
        self._open()
        renewal = self._renewals()[0]
        user = renewal.person_id.partner_id.user_ids[:1]
        renewal.with_user(user).sudo()._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=TODAY)
        row = self._rows(renewal)
        self.assertNotIn(renewal.person_id.partner_id, row.message_partner_ids)

    def test_tab_must_be_a_renewal_tab(self):
        with self.assertRaises(ValidationError):
            self.next_semester.his_acad_renewal_tab = "DATA BASE CVs"

    def test_no_row_without_a_tab_on_the_next_semester(self):
        self.next_semester.his_acad_renewal_tab = False
        self._open()
        renewal = self._renewals()[0]
        self._no(renewal)
        self.assertFalse(self._rows(renewal))

    def test_pending_and_confirm_for_the_integration_account_only(self):
        self._open()
        renewal = self._renewals()[0]
        self._no(renewal)
        Row = self.env["his.acad.sheet.row"]
        for key in ("hr", "pedagogy", "plain"):
            user = self.plain if key == "plain" else self.users[key]
            with self.assertRaises(AccessError):
                Row.with_user(user).pending()
        lines = Row.with_user(self.users["integration"]).pending()
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual((line["tab"], len(line["values"]), line["email"]), (TAB, 125, renewal.person_id.email))
        # Sheets serial of the timestamp (days since 1899-12-30), to the second.
        self.assertGreater(line["serial"], 46000)
        Row.with_user(self.users["integration"]).confirm([line["id"]])
        self.assertEqual(self._rows(renewal).state, "done")
        self.assertFalse(Row.with_user(self.users["integration"]).pending())

    def test_five_failures_raise_a_todo(self):
        self._open()
        renewal = self._renewals()[0]
        self._no(renewal)
        row = self._rows(renewal)
        Row = self.env["his.acad.sheet.row"].with_user(self.users["integration"])
        for _i in range(5):
            Row.confirm([], {str(row.id): "Google said no"})
        self.assertEqual((row.state, row.attempts), ("error", 5))
        self.assertTrue(row.activity_ids)
