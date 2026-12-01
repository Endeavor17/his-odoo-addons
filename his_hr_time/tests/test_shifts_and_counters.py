from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import ValidationError

from .common import MONDAY, HisTimeCase


class TestShiftsAndCounters(HisTimeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.afternoon = cls._calendar(cls, "Afternoon", *[(d, 13, 21) for d in range(5)])

    def _shift(self, **vals):
        return (
            self.env["his.hr.shift.change"]
            .with_user(self.manager_user)
            .create({"date_from": MONDAY, "date_to": MONDAY, **vals})
        )

    def test_shift_change_uses_other_calendar(self):
        self._punch("2027-03-08 13:00:00", "2027-03-08 21:00:00")
        self.Anomaly._his_match_day(MONDAY)
        self.assertEqual(self._anomalies(self.employee).kind, "late")
        self._shift(kind="schedule", employee_id=self.employee.id, calendar_id=self.afternoon.id)
        self.assertFalse(self._anomalies(self.employee))

    def test_swap_recomputes_both(self):
        self.teacher.resource_calendar_id = self.afternoon
        self._punch("2027-03-08 13:00:00", "2027-03-08 21:00:00")
        self._punch("2027-03-08 08:00:00", "2027-03-08 17:00:00", pid="1002")
        self.Anomaly._his_match_day(MONDAY)
        self.assertTrue(self._anomalies(self.employee))
        self.assertTrue(self._anomalies(self.teacher))
        self._shift(kind="swap", employee_id=self.employee.id, other_employee_id=self.teacher.id)
        self.assertFalse(self._anomalies(self.employee))
        self.assertFalse(self._anomalies(self.teacher))

    def test_shift_change_after_deadline_refused(self):
        old = fields.Date.today() - timedelta(days=10)
        with self.assertRaises(ValidationError):
            self._shift(
                kind="schedule", employee_id=self.employee.id, calendar_id=self.afternoon.id, date_from=old, date_to=old
            )

    def _anomaly(self, day, kind, state="open", minutes=0):
        return self.Anomaly.sudo().create(
            {"employee_id": self.employee.id, "work_date": day, "kind": kind, "state": state, "minutes": minutes}
        )

    def _march(self):
        self._anomaly(date(2027, 3, 1), "absence", "unjustified")
        self._anomaly(date(2027, 3, 2), "absence", "refused")
        self._anomaly(date(2027, 3, 3), "absence", "accepted")
        self._anomaly(date(2027, 3, 4), "late", "open", 20)
        self._anomaly(date(2027, 3, 5), "late", "unjustified", 15)
        self._anomaly(date(2027, 3, 8), "late", "accepted", 40)
        self._anomaly(date(2027, 4, 1), "absence", "unjustified")

    def test_counters(self):
        self._march()
        self.assertEqual(
            self.employee._his_month_counters(2027, 3), {"unjustified_days": 2, "late_count": 2, "late_minutes": 35}
        )

    def test_thresholds_off_when_empty(self):
        self._march()
        self.assertFalse(self.env["his.hr.time.alert"]._his_check_thresholds(date(2027, 3, 15)))

    def test_alert_once_per_month_with_history(self):
        self._march()
        Param = self.env["ir.config_parameter"].sudo()
        Param.set_param("his_hr.threshold_unjustified_days", 1)
        Param.set_param("his_hr.threshold_late_count", 5)
        Alert = self.env["his.hr.time.alert"]
        Alert._cron_his_monthly(today=date(2027, 4, 1))
        alert = Alert.search([("employee_id", "=", self.employee.id)])
        self.assertEqual((alert.kind, alert.value, alert.date), ("unjustified", 2, date(2027, 3, 1)))
        self.assertEqual(alert.activity_ids.user_id, self.manager_user | self.admin_user)
        Alert._cron_his_monthly(today=date(2027, 4, 1))
        self.assertEqual(Alert.search_count([("employee_id", "=", self.employee.id)]), 1)
        # Le salarie ne voit pas les alertes ; sa responsable si.
        self.assertEqual(Alert.with_user(self.manager_user).search([("employee_id", "=", self.employee.id)]), alert)

    def test_public_holiday_reminder_in_december(self):
        Alert = self.env["his.hr.time.alert"]
        Alert._cron_his_monthly(today=date(2027, 12, 1))
        reminder = Alert.search([("kind", "=", "public_holidays")])
        self.assertEqual(reminder.activity_ids.user_id, self.admin_user)
        Alert._cron_his_monthly(today=date(2027, 12, 1))
        self.assertEqual(Alert.search_count([("kind", "=", "public_holidays")]), 1)
