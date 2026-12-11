from datetime import date

from .common import HisLeaveCase


class TestAnnual(HisLeaveCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.annual = cls.env.ref("his_hr_leave.leave_type_annual")
        cls.unpaid = cls.env.ref("his_hr_leave.leave_type_unpaid")
        cls.worker = cls.env["hr.employee"].create(
            {"name": "Walid Worker", "contract_date_start": date(2020, 1, 1), "contract_type_id": cls.cdi.id}
        )

    def test_reference_period_runs_july_to_june(self):
        self.assertEqual(self.worker._his_reference_period(date(2027, 3, 15)), (date(2026, 7, 1), date(2027, 6, 30)))
        self.assertEqual(self.worker._his_reference_period(date(2027, 7, 1)), (date(2027, 7, 1), date(2028, 6, 30)))

    def test_entitlement_full_year_is_30(self):
        self.assertEqual(self.worker._his_entitlement(date(2026, 7, 1), date(2027, 6, 30)), 30)

    def test_entitlement_half_year_is_15(self):
        self.worker.contract_date_start = date(2027, 1, 1)
        self.assertEqual(self.worker._his_entitlement(date(2026, 7, 1), date(2027, 6, 30)), 15)

    def test_unpaid_leave_reduces_entitlement(self):
        leave = self.env["hr.leave"].create(
            {
                "employee_id": self.worker.id,
                "holiday_status_id": self.unpaid.id,
                "request_date_from": date(2026, 10, 1),
                "request_date_to": date(2026, 10, 31),
            }
        )
        leave.sudo()._action_validate(check_state=False)
        self.assertEqual(self.worker._his_non_accruing_days(date(2026, 7, 1), date(2027, 6, 30)), 31)
        self.assertEqual(self.worker._his_entitlement(date(2026, 7, 1), date(2027, 6, 30)), 27.5)

    def test_rounding_to_half(self):
        # 140 jours sur 365 : 11,507 -> 11,5
        self.worker.contract_date_start = date(2027, 2, 10)
        self.assertEqual(self.worker._his_entitlement(date(2026, 7, 1), date(2027, 6, 30)), 11.5)

    def test_cron_grants_once_valid_until_next_june(self):
        Allocation = self.env["hr.leave.allocation"]
        domain = [("employee_id", "=", self.worker.id), ("holiday_status_id", "=", self.annual.id)]
        self.env["hr.employee"]._cron_his_annual_allocation(today=date(2027, 7, 1))
        allocation = Allocation.search(domain)
        self.assertEqual(len(allocation), 1)
        self.assertEqual(allocation.state, "validate")
        self.assertEqual(allocation.number_of_days, 30)
        self.assertEqual((allocation.date_from, allocation.date_to), (date(2027, 7, 1), date(2028, 6, 30)))
        self.env["hr.employee"]._cron_his_annual_allocation(today=date(2027, 7, 2))
        self.env["hr.employee"]._cron_his_annual_allocation(today=date(2027, 8, 1))
        self.assertEqual(Allocation.search_count(domain), 1)

    def test_accruing_shown_to_employee(self):
        accruing = self.employee.with_user(self.employee_user).his_annual_accruing
        self.assertGreaterEqual(accruing, 0)

    def test_vacataire_accrues_no_leave(self):
        teacher = self.env["hr.employee"].create(
            {
                "name": "Vera Vacataire",
                "contract_date_start": date(2020, 1, 1),
                "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_vacataire").id,
            }
        )
        self.assertEqual(teacher._his_entitlement(date(2026, 7, 1), date(2027, 6, 30)), 0)
        self.env["hr.employee"]._cron_his_annual_allocation(today=date(2027, 7, 1))
        self.assertFalse(self.env["hr.leave.allocation"].search([("employee_id", "=", teacher.id)]))
        self.assertTrue(self.env["hr.leave.allocation"].search([("employee_id", "=", self.worker.id)]), "CDI control")
