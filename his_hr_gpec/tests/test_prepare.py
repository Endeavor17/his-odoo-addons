from odoo.tests import tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError

from .common import HisGpecCase


@tagged("post_install", "-at_install")
class TestPrepare(HisGpecCase):
    def test_prepare_reviews_validated_only(self):
        self._ev(self.employee, rating="3")
        self._ev(self.other_emp, state="manager")
        director_emp = self.env["hr.employee"].create({"name": "Driss", "user_id": self.director_user.id})
        self._ev(director_emp)
        gpec = self._prepared()
        review = self._review(gpec, self.employee)
        self.assertEqual(review.performance, "3")
        self.assertTrue(review.evaluation_id)
        self.assertFalse(self._review(gpec, self.other_emp))
        self.assertFalse(self._review(gpec, director_emp))

    def test_department_sheets(self):
        self._ev(self.employee)
        review = self._review(self._prepared(), self.employee)
        self.assertEqual((review.sheet_id.kind, review.sheet_id.department_id), ("department", self.dept_a))
        self.assertEqual(review.sheet_id.manager_user_id, self.manager_user)
        self.assertFalse(review.sheet_id.director_run)

    def test_manager_placed_in_parent_sheet(self):
        self.manager_emp.department_id = self.dept_a
        self._ev(self.manager_emp)
        sheet = self._review(self._prepared(), self.manager_emp).sheet_id
        self.assertEqual((sheet.kind, sheet.director_run), ("management", True))

    def test_manager_placed_in_parent_department(self):
        self.manager_emp.department_id = self.dept_a
        self.dept_a.parent_id = self.dept_b
        self._ev(self.manager_emp)
        sheet = self._review(self._prepared(), self.manager_emp).sheet_id
        self.assertEqual(
            (sheet.kind, sheet.department_id, sheet.manager_user_id), ("department", self.dept_b, self.receiving_user)
        )

    def test_hr_staff_in_hr_team(self):
        head_emp = self._emp_of(self.head_user)
        head_emp.department_id = self.dept_b
        self.dept_b.manager_id = head_emp
        self._ev(head_emp)
        sheet = self._review(self._prepared(), head_emp).sheet_id
        self.assertEqual((sheet.kind, sheet.director_run), ("hr", True))

    def test_no_department_sheet(self):
        payroll_emp = self._emp_of(self.payroll_user)
        self._ev(payroll_emp)
        self.assertEqual(self._review(self._prepared(), payroll_emp).sheet_id.kind, "none")

    def test_sheet_for_department_without_review(self):
        self.other_emp.department_id = self.dept_b
        gpec = self._prepared()
        sheet = gpec.sheet_ids.filtered(lambda s: s.department_id == self.dept_b)
        self.assertTrue(sheet)
        self.assertEqual(sheet.review_count, 0)

    def test_prefill_from_confidential(self):
        self.employee.sudo().contract_date_end = "2027-12-31"
        self._ev(self.employee, incentive="financial", renewal="end", comment="See notes")
        review = self._review(self._prepared(), self.employee)
        self.assertEqual(sorted(review.action_ids.mapped("kind")), ["financial", "non_renewal"])
        self.assertTrue(all(review.action_ids.mapped("from_evaluation")))

    def test_prepare_skips_renewal_without_end(self):
        payroll_emp = self._emp_of(self.payroll_user)
        self._ev(payroll_emp, renewal="end", comment="Too many absences")
        review = self._review(self._prepared(), payroll_emp)
        self.assertFalse(review.action_ids)
        self.assertIn("Too many absences", review.opinion)

    def test_prepare_twice(self):
        self.employee.sudo().contract_date_end = "2027-12-31"
        self._ev(self.employee, incentive="recognition")
        gpec = self._prepared()
        counts = (len(gpec.sheet_ids), len(gpec.review_ids), len(gpec.review_ids.action_ids))
        gpec.with_user(self.talent_user).action_prepare()
        self.assertEqual((len(gpec.sheet_ids), len(gpec.review_ids), len(gpec.review_ids.action_ids)), counts)

    def test_launch_tasks(self):
        self._ev(self.employee)
        self._ev(self._emp_of(self.head_user))
        gpec = self._prepared()
        gpec.with_user(self.talent_user).action_launch()
        self.assertEqual(gpec.state, "running")
        dept = gpec.sheet_ids.filtered(lambda s: s.department_id == self.dept_a)
        hr = gpec.sheet_ids.filtered(lambda s: s.kind == "hr")
        self.assertEqual(dept.activity_ids.user_id, self.talent_user)
        self.assertEqual(str(dept.activity_ids.date_deadline), "2027-05-15")
        self.assertEqual(hr.activity_ids.user_id, self.director_user)

    def test_one_campaign_per_year(self):
        self._gpec()
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError), self.cr.savepoint():
            self._gpec()
