from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import freeze_time

from .common import MONDAY, HisTimeCase, utc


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

    def test_manager_cannot_change_own_shift(self):
        with self.assertRaises(AccessError):
            self._shift(kind="schedule", employee_id=self.manager_emp.id, calendar_id=self.afternoon.id)
        with self.assertRaises(AccessError):
            self._shift(kind="swap", employee_id=self.employee.id, other_employee_id=self.manager_emp.id)

    def _own_shift_refused(self):
        return self.assertRaisesRegex(AccessError, "own shift")

    def test_officer_cannot_change_own_shift(self):
        Shift = self.env["his.hr.shift.change"]
        dates = {"date_from": MONDAY, "date_to": MONDAY}
        for user in (self.attendance_user, self.admin_user):
            me = user.employee_id
            mine = {"kind": "schedule", "employee_id": me.id, "calendar_id": self.afternoon.id}
            swap = {"kind": "swap", "employee_id": self.employee.id, "other_employee_id": me.id}
            for vals in (mine, swap):
                with self.subTest(user.name, kind=vals["kind"]), self._own_shift_refused(), self.cr.savepoint():
                    Shift.with_user(user).create({**dates, **vals})
            other = Shift.with_user(user).create({**dates, **mine, "employee_id": self.employee.id})
            with self.subTest(user.name, step="write"), self._own_shift_refused(), self.cr.savepoint():
                other.write({"employee_id": me.id})
            own = Shift.create({**dates, **mine}).with_user(user)
            with self.subTest(user.name, step="extend"), self._own_shift_refused(), self.cr.savepoint():
                own.write({"date_to": MONDAY + timedelta(days=1)})
            with self.subTest(user.name, step="unlink"), self._own_shift_refused(), self.cr.savepoint():
                own.unlink()

    def test_shift_change_into_night_redates_punches(self):
        night = self._calendar("Night", *[(d, 20, 24) for d in range(7)], *[(d, 0, 6) for d in range(7)], day_start=12)
        with freeze_time("2027-03-09 13:00:00"):
            self._punch("2027-03-08 19:58:00", "2027-03-09 06:03:00")
            self.assertNotEqual(*self.Punch.search([("personnel_id", "=", "1001")]).mapped("work_date"))
            self._shift(kind="schedule", employee_id=self.employee.id, calendar_id=night.id)
            self.assertEqual(set(self.Punch.search([("personnel_id", "=", "1001")]).mapped("work_date")), {MONDAY})
            att = self.env["hr.attendance"].search([("employee_id", "=", self.employee.id)])
            self.assertEqual((att.check_in, att.check_out), (utc(2027, 3, 8, 19, 58), utc(2027, 3, 9, 6, 3)))
            self.assertFalse(self._anomalies(self.employee))

    def test_shift_change_can_be_extended_later(self):
        change = self._shift(kind="schedule", employee_id=self.employee.id, calendar_id=self.afternoon.id)
        with freeze_time("2027-03-20 10:00:00"):
            change.date_to = date(2027, 3, 22)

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
        Alert._cron_his_monthly(today=date(2027, 4, 8))
        alert = Alert.search([("employee_id", "=", self.employee.id)])
        self.assertEqual((alert.kind, alert.value, alert.date), ("unjustified", 2, date(2027, 3, 1)))
        self.assertEqual(alert.activity_ids.user_id, self.manager_user | self.admin_user)
        Alert._cron_his_monthly(today=date(2027, 4, 8))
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
