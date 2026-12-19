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

    def test_overtime_balance_is_recovery_left(self):
        recovery = self.env.ref("his_hr_time.leave_type_recovery")
        credit = (
            self.env["hr.leave.allocation"]
            .sudo()
            .create(
                {
                    "name": "Recovery",
                    "employee_id": self.employee.id,
                    "holiday_status_id": recovery.id,
                    "number_of_days": 5 / self.employee._get_hours_per_day(date(2027, 3, 1)),
                    "date_from": date(2027, 3, 1),
                    "date_to": date(2027, 4, 30),
                    "his_origin": "overtime",
                }
            )
        )
        if credit.state != "validate":
            credit.action_approve()
        credit.his_paid_hours = 2
        self._overtime(date(2027, 3, 3), 4)  # payee par la feuille, pas un solde de recuperation
        self.assertAlmostEqual(self._departure().overtime_hours, 3, places=2)

    def test_hr_can_correct_balance(self):
        departure = self._departure()
        departure.leave_balance_days = 12
        departure.flush_recordset()
        departure.invalidate_recordset()
        self.assertEqual(departure.leave_balance_days, 12)
