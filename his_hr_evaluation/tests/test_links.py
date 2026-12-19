from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisEvaluationCase


@tagged("post_install", "-at_install")
class TestEvaluationLinks(HisEvaluationCase):
    def _done(self, employee=None, year=2027, rating="3", renewal="end"):
        campaign = self.Campaign.sudo().search([("year", "=", year)]) or self._campaign(year=year)
        ev = self._evaluation("done", employee=employee, campaign=campaign)
        ev.sudo().overall_rating = rating
        ev.private_id.sudo().renewal = renewal
        return ev

    def test_mobility_shows_latest(self):
        self._done(year=2026, rating="2")
        ev27 = self._done(year=2027, rating="4")
        req = self._request()
        talent = self._as(req, self.talent_user)
        self.assertEqual(talent.his_evaluation_id, ev27)
        self.assertEqual(talent.his_evaluation_rating, "4")
        self.assertEqual(self._as(req, self.director_user).his_evaluation_rating, "4")
        for user in (self.employee_user, self.receiving_user):
            with self.assertRaises(AccessError):
                self._as(req, user).read(["his_evaluation_rating"])

    def test_contract_review_renewal(self):
        self._done()
        review = (
            self.env["his.hr.contract.review"]
            .sudo()
            .create({"employee_id": self.employee.id, "kind": "contract_end", "due_date": "2027-04-30"})
        )
        head = self._as(review, self.head_user)
        self.assertEqual(head.his_evaluation_rating, "3")
        self.assertEqual(head.his_evaluation_renewal, "end")
        for user in (self.payroll_user, self.manager_user):
            with self.assertRaises(AccessError):
                self._as(review, user).read(["his_evaluation_renewal"])

    def test_empty_for_own(self):
        talent_emp = self.env["hr.employee"].create(
            {"name": "Tarik Talent", "user_id": self.talent_user.id, "parent_id": self.manager_emp.id}
        )
        self._done(employee=talent_emp)
        req = (
            self.env["his.hr.mobility.request"]
            .sudo()
            .create({"employee_id": talent_emp.id, "kind": "transfer", "target_department_id": self.dept_b.id})
        )
        self.assertFalse(self._as(req, self.talent_user).his_evaluation_id)
        self.assertTrue(self._as(req, self.director_user).his_evaluation_id)

    def test_todo_kind(self):
        ev = self._start()
        act = ev.sudo().activity_ids[:1]
        self.assertEqual(act.his_hr_kind, "Annual evaluation")
        self.assertTrue(act.his_is_hr)
