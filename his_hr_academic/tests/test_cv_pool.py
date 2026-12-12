from odoo.tests import tagged

from .common import HisAcadCase
from .test_need import NeedMixin


@tagged("post_install", "-at_install")
class TestCvPool(NeedMixin, HisAcadCase):
    """W6: the Faculty Affairs "DATA BASE CVs" rows, sent once by n8n (R4-3, R4-4, R4-7)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._need_setup()
        cls.Import = cls.env["his.acad.import"].with_user(cls.users["integration"])
        cls.pool = cls.env.ref("his_hr_academic.job_acad_pool")
        cls.spec = cls.env["his.academic.specialty"].create(
            {"code": "LSI", "name": "Bachelor Computer Systems", "faculty_id": cls.mi.id}
        )

    def _row(self, key="Prof.Pool@example.dz", **data):
        base = {
            "Full Name (FR)": "Pool Teacher",
            "Phone": "0550 00 00 00",
            "Personal Email": "Prof.Pool@example.dz",
            "Faculty": "MI",
            "Academic Rank": 'استاذ محاضر "أ"',
            "Availability": "Saturday 08:30-16:00 | Sunday 08:30-11:30 | Friday 09:00-12:00",
            "HIS Specialty": "Bachelor Computer Systems, Master Unknown",
            "HIS Modules (ranked)": "1. Need module A (studied_before: Yes, in_specialty: Yes, years_experience: 3)"
            " | 2. NDB10N (studied_before: No, in_specialty: Yes, years_experience: 0)"
            " | 3. Some other course (studied_before: No, in_specialty: No, years_experience: 0)",
            "Arabic Proficiency": "بطلاقة",
            "French Proficiency": "طلاقة",
            "English Proficiency": "مستوى محادثة",
            "Consent: Accuracy": "Yes",
            "Consent: Data Processing": "Yes",
            "Status": "Qualified",
        }
        base.update(data)
        return [{"key": key, "data": base}]

    def _pool_apps(self, email="prof.pool@example.dz"):
        Applicant = self.env["hr.applicant"].sudo().with_context(active_test=False)
        return Applicant.search([("job_id", "=", self.pool.id), ("email_from", "=ilike", email)])

    def test_consented_row_creates_pool_applicant(self):
        before = len(self.env["mail.mail"].sudo().search([]))
        self.assertEqual(self.Import.submit("cv_pool", self._row())["applied"], 1)
        app = self._pool_apps()
        self.assertEqual(len(app), 1)
        self.assertEqual(app.his_acad_state, "in_pool")
        self.assertTrue(app.his_pool_consent)
        self.assertEqual(app.partner_name, "Pool Teacher")
        self.assertEqual(app.his_acad_faculty_id, self.mi)
        self.assertEqual(app.his_acad_specialty_id, self.spec)
        self.assertEqual(app.his_acad_wish_ids.sorted("sequence").module_id, self.mod_a | self.mod_b)
        self.assertIn("Some other course", app.his_acad_wishes_text)
        self.assertIn("Master Unknown", app.his_acad_wishes_text)
        self.assertEqual(len(self.env["mail.mail"].sudo().search([])), before, "no form link mailed")
        self.assertIn("CV registered", app.his_step_ids.mapped("step"))

    def test_active_teacher_without_consent_is_imported(self):
        row = self._row(**{"Consent: Accuracy": "-", "Consent: Data Processing": "-", "Status": "Active"})
        self.assertEqual(self.Import.submit("cv_pool", row)["applied"], 1)
        app = self._pool_apps()
        self.assertEqual(len(app), 1)
        self.assertFalse(app.his_pool_consent)

    def test_row_without_consent_is_not_stored(self):
        row = self._row(**{"Consent: Accuracy": "-", "Consent: Data Processing": "-"})
        self.Import.submit("cv_pool", row)
        self.assertFalse(self._pool_apps())
        rec = self.env["his.acad.import"].sudo().search([("source", "=", "cv_pool")])
        self.assertEqual(len(rec), 1)
        self.assertEqual(list(rec.payload), ["skipped"])
        self.assertNotIn("example.dz", rec.key.lower(), "the key is no personal data either")
        self.assertEqual(self.Import.submit("cv_pool", row)["unchanged"], 1)

    def test_excluded_is_skipped(self):
        self.Import.submit("cv_pool", self._row(Status="Excluded"))
        self.assertFalse(self._pool_apps())
        rec = self.env["his.acad.import"].sudo().search([("source", "=", "cv_pool")])
        self.assertEqual(rec.payload, {"skipped": "excluded"})

    def test_same_row_twice_is_one_applicant(self):
        self.Import.submit("cv_pool", self._row())
        self.assertEqual(self.Import.submit("cv_pool", self._row())["unchanged"], 1)
        self.Import.submit("cv_pool", self._row(Phone="0661 11 11 11"))
        app = self._pool_apps()
        self.assertEqual(len(app), 1)
        self.assertEqual(app.partner_phone, "0661 11 11 11")
        self.assertEqual(len(app.his_acad_wish_ids), 2)

    def test_availability_and_language_mapping(self):
        self.Import.submit("cv_pool", self._row())
        app = self._pool_apps()
        got = {(d.weekday, d.period) for d in app.his_acad_daypart_ids}
        self.assertEqual(got, {("sat", "morning"), ("sat", "afternoon"), ("sun", "morning")})
        self.assertTrue(app.his_acad_teach_ar)
        self.assertTrue(app.his_acad_teach_fr)
        self.assertFalse(app.his_acad_teach_en)

    def test_rank_mapping(self):
        Model = self.env["his.acad.import"]
        cases = {
            "استاذ التعليم العالي": "PROF",
            "أستاذ التعليم العالي": "PROF",
            'استاذ محاضر "أ"': "MCA",
            'استاذ محاضر "ب"': "MCB",
            'استاذ مساعد "أ"': "MAA",
            'استاذ مساعد "ب"': "MAB",
            "دكتور متخرج": "PHD",
            "طالب دكتوراه": "PHD",
            "أستاذ معين / مستخلف / متربص / مؤقت": "VAC",
            'استاذ مساعد "أ", دكتور متخرج': "MAA",
            "أخرى": False,
            "-": False,
        }
        for label, code in cases.items():
            self.assertEqual(Model._his_cv_rank(label), code, label)

    # --- revue 4.6 -------------------------------------------------------------------------

    def test_shared_key_two_names_goes_to_review(self):
        self.Import.submit("cv_pool", self._row())
        other = self._row(**{"Full Name (FR)": "Other Person", "Phone": "0770 99 99 99"})
        self.assertEqual(self.Import.submit("cv_pool", other)["review"], 1)
        app = self._pool_apps()
        self.assertEqual((len(app), app.partner_name, app.partner_phone), (1, "Pool Teacher", "0550 00 00 00"))
        self.assertEqual(self.Import.submit("cv_pool", other)["unchanged"], 1)

    def test_consent_withdrawn_erases_pool_applicant(self):
        self.Import.submit("cv_pool", self._row())
        app_id = self._pool_apps().id
        person = self._pool_apps().his_staff_person_id
        self.assertTrue(person)
        self.Import.submit("cv_pool", self._row(**{"Consent: Accuracy": "-", "Consent: Data Processing": "-"}))
        self.assertFalse(self._pool_apps())
        self.assertFalse(person.exists())
        Step = self.env["his.acad.step"].sudo()
        self.assertFalse(Step.search([("res_model", "=", "hr.applicant"), ("res_id", "=", app_id)]))
        rec = self.env["his.acad.import"].sudo().search([("source", "=", "cv_pool")])
        self.assertEqual((rec.payload, rec.res_id), ({"skipped": "no consent"}, 0))
