from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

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
        self.assertEqual(rate.with_user(self.users["pedagogy"]).amount, 4900)
        with self.assertRaises(AccessError):
            rate.with_user(self.users["pedagogy"]).amount = 1
        with self.assertRaises(AccessError):
            rate.with_user(self.plain).read(["amount"])
