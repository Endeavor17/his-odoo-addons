from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisGpecCase


@tagged("post_install", "-at_install")
class TestLinks(HisGpecCase):
    def _decided(self, employee=None):
        employee = employee or self.employee
        employee.sudo().write({"contract_date_start": "2026-01-01", "contract_date_end": "2027-12-31"})
        self._ev(employee, renewal="end")
        gpec = self._prepared()
        review = self._review(gpec, employee)
        review.potential = "medium"
        review.action_ids.decision = "approved"
        review.sheet_id.state = "decision"
        review.sheet_id.with_user(self.director_user).action_decide()
        return review

    def test_contract_review_shows_non_renewal(self):
        self._decided()
        cr = (
            self.env["his.hr.contract.review"]
            .sudo()
            .create({"employee_id": self.employee.id, "kind": "contract_end", "due_date": "2027-04-30"})
        )
        head = self._as(cr, self.head_user)
        self.assertTrue(head.his_gpec_non_renewal)
        self.assertEqual(head.his_gpec_year, 2027)
        with self.assertRaises(AccessError):
            self._as(cr, self.payroll_user).read(["his_gpec_non_renewal"])

    def test_mobility_shows_category(self):
        review = self._decided()
        req = self._request()
        self.assertEqual(self._as(req, self.talent_user).his_gpec_category_id, review.category_id)
        with self.assertRaises(AccessError):
            self._as(req, self.employee_user).read(["his_gpec_category_id"])

    def test_empty_for_own(self):
        head_emp = self._emp_of(self.head_user)
        self._decided(head_emp)
        cr = (
            self.env["his.hr.contract.review"]
            .sudo()
            .create({"employee_id": head_emp.id, "kind": "contract_end", "due_date": "2027-04-30"})
        )
        self.assertFalse(self._as(cr, self.head_user).his_gpec_non_renewal)

    def test_employee_button_counts_under_rules(self):
        self._decided()
        self.assertEqual(self._as(self.employee, self.talent_user).his_gpec_review_count, 1)

    def test_todo_kinds(self):
        self._ev(self.employee)
        gpec = self._prepared()
        gpec.with_user(self.talent_user).action_launch()
        act = gpec.sheet_ids.sudo().activity_ids[:1]
        self.assertEqual(act.his_hr_kind, "GPEC")
