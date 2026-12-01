from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError

from .common import HisTimeCase

SATURDAY = date(2027, 3, 13)


class TestOvertime(HisTimeCase):
    def _request(self, day=SATURDAY, hours=4, kind="planned", employee=None, user=None):
        return (
            self.env["his.hr.overtime.request"]
            .with_user(user or self.manager_user)
            .create(
                {
                    "employee_id": (employee or self.employee).id,
                    "date": day,
                    "hours": hours,
                    "kind": kind,
                    "reason": "Exams",
                }
            )
        )

    def _lines(self, day=SATURDAY):
        return self.env["hr.attendance.overtime.line"].search(
            [("employee_id", "=", self.employee.id), ("date", "=", day)]
        )

    def _work_saturday(self):
        self._punch("2027-03-13 08:00:00", "2027-03-13 12:00:00")

    def test_ruleset_and_validation_installed(self):
        self.assertEqual(self.employee.sudo().version_id.ruleset_id, self.env.ref("his_hr_time.ruleset_dz"))
        self.assertEqual(self.env.company.attendance_overtime_validation, "by_manager")

    def test_preapproved_overtime_auto_approved(self):
        request = self._request()
        self.assertEqual(request.state, "approved")
        self._work_saturday()
        lines = self._lines()
        self.assertAlmostEqual(sum(lines.mapped("duration")), 4, places=2)
        self.assertEqual(set(lines.mapped("status")), {"approved"})

    def test_overtime_beyond_request_waits(self):
        self._request(hours=2)
        self._work_saturday()
        self.assertEqual(set(self._lines().mapped("status")), {"to_approve"})

    def test_overtime_without_request_waits_then_request_approves(self):
        self._work_saturday()
        self.assertEqual(set(self._lines().mapped("status")), {"to_approve"})
        self._request()
        self.assertEqual(set(self._lines().mapped("status")), {"approved"})

    def test_emergency_after_the_fact_within_deadline(self):
        yesterday = fields.Date.today() - timedelta(days=1)
        request = self._request(day=yesterday, hours=3, kind="emergency")
        self.assertEqual(request.state, "approved")
        line = self.env["hr.attendance.overtime.line"].create(
            {"employee_id": self.employee.id, "date": yesterday, "duration": 3}
        )
        self.assertEqual(line.status, "approved")

    def test_emergency_too_late_refused(self):
        with self.assertRaises(ValidationError):
            self._request(day=fields.Date.today() - timedelta(days=10), kind="emergency")
        with self.assertRaises(ValidationError):
            self._request(day=fields.Date.today() + timedelta(days=1), kind="emergency")
        with self.assertRaises(ValidationError):
            self._request(day=fields.Date.today() - timedelta(days=1), kind="planned")

    def test_manager_requests_only_for_own_team(self):
        outsider = self.env["hr.employee"].create({"name": "Outsider"})
        with self.assertRaises(AccessError):
            self._request(employee=outsider)
        with self.assertRaises(AccessError):
            self._request(employee=self.manager_emp)
        with self.assertRaises(AccessError):
            self._request(user=self.employee_user)

    def test_manager_cannot_approve_own_request(self):
        request = self._request()
        with self.assertRaises(AccessError):
            request.with_user(self.manager_user).write({"state": "approved"})
        # Ni detourner une demande approuvee vers soi, ni en gonfler les heures.
        for vals in ({"employee_id": self.manager_emp.id}, {"hours": 10}, {"date": SATURDAY + timedelta(days=1)}):
            with self.assertRaises(AccessError):
                request.with_user(self.manager_user).write(vals)
        self.assertEqual(request.requested_by_id, self.manager_user)

    def test_weekday_overtime_beyond_40_hours_preapproved(self):
        # Semaine du 15 mars : 9 h par jour (pause deduite), 45 h ; la regle des
        # 40 h date l'excedent en fin de semaine, la demande est du mardi.
        self._request(day=date(2027, 3, 16), hours=5)
        for day in range(15, 20):
            self._punch("2027-03-%02d 08:00:00" % day, "2027-03-%02d 18:00:00" % day)
        lines = self.env["hr.attendance.overtime.line"].search(
            [
                ("employee_id", "=", self.employee.id),
                ("date", ">=", date(2027, 3, 15)),
                ("date", "<=", date(2027, 3, 21)),
            ]
        )
        self.assertTrue(lines)
        self.assertEqual(set(lines.mapped("status")), {"approved"})

    def test_hr_manager_approves_above_threshold(self):
        self.env["ir.config_parameter"].sudo().set_param("his_hr.overtime_hr_threshold_hours", 5)
        self.assertEqual(self._request(hours=4).state, "approved")
        second = self._request(day=SATURDAY + timedelta(days=1), hours=3)
        self.assertEqual(second.state, "waiting")
        self.assertEqual(second.activity_ids.user_id, self.head_user)
        with self.assertRaises(AccessError):
            second.with_user(self.manager_user).action_his_approve()
        second.with_user(self.head_user).action_his_approve()
        self.assertEqual(second.state, "approved")
        self.assertFalse(second.activity_ids)
