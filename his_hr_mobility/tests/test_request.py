from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisMobilityCase


@tagged("post_install", "-at_install")
class TestRequest(HisMobilityCase):
    def test_employee_submits_own_request(self):
        req = self._request()
        self.assertEqual((req.origin, req.state), ("employee", "draft"))
        req.action_submit()
        self.assertEqual(req.state, "study")
        self.assertEqual(req.current_job_id, self.staff_job)
        self.assertEqual(req.current_department_id, self.dept_a)
        self.assertEqual(req.current_manager_id, self.manager_emp)
        self.assertEqual(req.target_manager_id, self.receiving_emp)
        act = req.sudo().activity_ids.filtered(lambda a: a.user_id == self.talent_user)
        self.assertEqual(act.date_deadline, date(2027, 3, 14))

    def test_manager_submits_for_report_only(self):
        req = self._request(user=self.manager_user)
        self.assertEqual(req.origin, "manager")
        head_emp = self.head_user.employee_ids[:1]
        with self.assertRaises(AccessError):
            self._request(user=self.manager_user, employee_id=head_emp.id)
        with self.assertRaises(AccessError):
            self._request(employee_id=self.teacher.id)

    def test_window_closed_refused_except_talent(self):
        self.env.company.write(
            {"his_hr_mobility_window_start": "2027-01-01", "his_hr_mobility_window_end": "2027-01-31"}
        )
        with self.assertRaises(UserError):
            self._request().action_submit()
        req = self._request(user=self.talent_user)
        self.assertEqual(req.origin, "talent")
        req.action_submit()
        self.assertEqual(req.state, "study")

    def test_target_required_by_kind(self):
        with self.assertRaises(UserError):
            self._request(kind="promotion", target_department_id=False).action_submit()
        with self.assertRaises(UserError):
            self._request(kind="transfer", target_department_id=False).action_submit()
        promo = self._request(kind="promotion", target_department_id=False, target_job_id=self.target_job.id)
        self.assertEqual(promo.target_department_id, self.dept_b)

    def test_seniority_and_matching_computed(self):
        self._give_skills(self.employee, a=80, b=30)
        req = self._request(kind="job_change", target_job_id=self.target_job.id)
        talent = req.with_user(self.talent_user)
        self.assertEqual((talent.seniority_months, talent.matching_score), (14, 79))

    def test_state_only_by_methods(self):
        req = self._request()
        with self.assertRaises(UserError):
            req.with_user(self.talent_user).write({"state": "approved"})
