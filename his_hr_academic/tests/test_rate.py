from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisAcadCase


@tagged("post_install", "-at_install")
class TestRate(HisAcadCase):
    def _rate(self, *args):
        return self.env["his.acad.rate"]._his_hourly_rate(*args)

    def test_in_presence_by_grade_and_department(self):
        # figures of the "HR ACADEMIC" tab: base 2,500 + supplement
        self.assertEqual(self._rate("in_presence", "PROF", "MI"), 4200)
        self.assertEqual(self._rate("in_presence", "MCA", "DSP"), 3000)
        self.assertEqual(self._rate("in_presence", "VAC", "SEGC"), 2500)
        self.assertEqual(self._rate("in_presence", "PHD", "MI"), 3000)
        self.assertEqual(self._rate("in_presence", "MAA", "EDU"), 2800)

    def test_flipped_same_for_every_grade(self):
        for grade in ("PROF", "VAC", "MAB"):
            self.assertEqual(self._rate("flipped_content", grade, "info"), 4850)
            self.assertEqual(self._rate("flipped_content", grade, "law_edu"), 4250)
        self.assertEqual(self._rate("flipped_content", "MCA", "sb"), 3750)

    def test_annex_02_prof_row(self):
        self.assertEqual(self._rate("flipped_inclass", "MCB", "eco"), 5050)
        self.assertEqual(self._rate("flipped_inclass", "MCB", "info"), 5450)
        self.assertEqual(self._rate("flipped_inclass", "MCB", "law_edu"), 4450)

    def test_missing_rate_raises(self):
        with self.assertRaises(UserError) as caught:
            self._rate("in_presence", "MAB", "MI")
        self.assertIn("MAB", str(caught.exception))
        self.assertIn("MI", str(caught.exception))
        with self.assertRaises(UserError):
            self._rate("flipped_content", "PROF", False)

    def test_only_faculty_affairs_edits_rates(self):
        rate = self.env["his.acad.rate"].search([("family", "=", "flipped_content"), ("domain", "=", "info")])
        rate.with_user(self.users["hr"]).amount = 4900
        self.assertEqual(self._rate("flipped_content", "PROF", "info"), 4900)
        self.env.invalidate_all()
        self.assertEqual(rate.with_user(self.users["director"]).amount, 4900)
        with self.assertRaises(AccessError):
            rate.with_user(self.users["director"]).amount = 1
        # Grid x grade x hours gives a teacher's pay: programme heads do not read it.
        menu = self.env.ref("his_hr_academic.menu_acad_rate")
        self.assertNotIn(self.env.ref("his_hr_academic.group_acad_pedagogy"), menu.group_ids)
        for user in (self.users["pedagogy"], self.plain):
            with self.assertRaises(AccessError):
                rate.with_user(user).read(["amount"])

    def test_exact_grade_beats_any(self):
        self.env["his.acad.rate"].create(
            {"family": "flipped_content", "grade": "PROF", "domain": "info", "amount": 6000}
        )
        self.assertEqual(self._rate("flipped_content", "PROF", "info"), 6000)
        self.assertEqual(self._rate("flipped_content", "MCA", "info"), 4850)

    def test_zero_rate_refused(self):
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            self.env["his.acad.rate"].create({"family": "in_presence", "grade": "MAB", "domain": "MI", "amount": 0})

    def test_domain_written_as_the_family_expects(self):
        Rate = self.env["his.acad.rate"]
        for family, domain in (("in_presence", "mi"), ("in_presence", "info"), ("flipped_content", "MI")):
            with self.assertRaises(ValidationError, msg=f"{family}/{domain}"):
                Rate.create({"family": family, "grade": "MAB", "domain": domain, "amount": 3000})
        rate = Rate.create({"family": "in_presence", "grade": "MAB", "domain": " MI ", "amount": 3000})
        self.assertEqual(rate.domain, "MI")
        self.assertEqual(self._rate("in_presence", "MAB", "MI"), 3000)

    def test_annex_02_sb_has_no_supplement(self):
        # FLP fee grid: S.B carries no grade supplement, 2,500 x 1.5 for every grade
        self.assertEqual(self._rate("flipped_inclass", "PROF", "sb"), 3750)

    def test_rate_change_is_logged(self):
        rate = self.env["his.acad.rate"].search([("family", "=", "flipped_content"), ("domain", "=", "info")])
        mine = rate.with_user(self.users["hr"])
        mine.amount = 4900
        mine.amount = 4900  # unchanged: nothing to log
        Step = self.env["his.acad.step"]
        step = Step.search([("res_model", "=", "his.acad.rate"), ("res_id", "=", rate.id)])
        self.assertEqual(
            (step.user_id, step.step, step.reason), (self.users["hr"], "Rate changed", "amount: 4850 -> 4900")
        )
        mine.unlink()
        self.assertTrue(Step.search([("res_model", "=", "his.acad.rate"), ("step", "=", "Rate removed")]))
