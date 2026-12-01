from datetime import date

from .common import HisPayCase


class TestDeparture(HisPayCase):
    def _departure(self, day=date(2027, 3, 31)):
        return self.env["his.hr.departure"].create(
            {
                "employee_id": self.employee.id,
                "reason": "resignation",
                "resignation_received_on": date(2027, 3, 1),
                "effective_date": day,
            }
        )

    def test_leave_balance_computed(self):
        self._leave(self.annual, date(2027, 2, 15), date(2027, 2, 17))
        departure = self._departure()
        accrued = self.employee._his_entitlement(date(2026, 7, 1), date(2027, 3, 31))
        self.assertEqual(departure.leave_balance_days, round((10 - 3 + accrued) * 2) / 2)

    def test_overtime_since_last_export(self):
        self._overtime(date(2027, 2, 10), 2)
        self._overtime(date(2027, 3, 3), 3)
        self._overtime(date(2027, 3, 3), 1, status="to_approve")
        departure = self._departure()
        self.assertEqual(departure.overtime_hours, 5)
        self._exported()
        departure.effective_date = date(2027, 3, 30)
        self.assertEqual(departure.overtime_hours, 3)

    def test_hr_can_correct_balance(self):
        departure = self._departure()
        departure.leave_balance_days = 12
        departure.flush_recordset()
        departure.invalidate_recordset()
        self.assertEqual(departure.leave_balance_days, 12)
