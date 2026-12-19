"""La recuperation (TO-BE 02c) : credit a la validation de la semaine, date fixee
dans la demande ou par la responsable, relance a J+7, derogation de la direction."""

from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests.common import freeze_time

from .test_overtime_week import MONDAY_AFTER_A, MONDAY_AFTER_B, WEEK_A, WEEK_B, OvertimeWeekCase

VALIDATION_B = "2027-03-22 09:00:00"


class TestRecovery(OvertimeWeekCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.recovery_type = cls.env.ref("his_hr_time.leave_type_recovery")
        cls.Allocation = cls.env["hr.leave.allocation"]

    def _validated_b(self, recovery_date=False, validate_at=VALIDATION_B):
        recovery = self._request(day=date(2027, 3, 16), hours=4, counterpart="recovery", recovery_date=recovery_date)
        recovery.with_user(self.employee_user).action_his_agree()
        self._request(day=date(2027, 3, 17), hours=1)
        self._work_week_b()
        self._run_weeks(MONDAY_AFTER_B)
        with freeze_time(validate_at):
            self._week(monday=WEEK_B).with_user(self.head_user).action_his_validate()
        return recovery

    def _credits(self, employee=None):
        return self.Allocation.sudo().search(
            [("employee_id", "=", (employee or self.employee).id), ("holiday_status_id", "=", self.recovery_type.id)]
        )

    def _recovery_leaves(self):
        return (
            self.env["hr.leave"]
            .sudo()
            .search([("employee_id", "=", self.employee.id), ("holiday_status_id", "=", self.recovery_type.id)])
        )

    def _plan(self, credit, day, hours, user=None):
        return (
            self.env["his.hr.recovery.plan"]
            .with_user(user or self.manager_user)
            .create({"allocation_id": credit.id, "date": day, "hours": hours})
            .action_confirm()
        )

    # --- Credit et absence (Δ1, Δ2, Δ4) ------------------------------------------

    def test_credit_created_on_validation(self):
        self._validated_b()
        credit = self._credits()
        self.assertEqual(len(credit), 1)
        self.assertEqual(credit.state, "validate")
        self.assertEqual(credit.his_origin, "overtime")
        self.assertAlmostEqual(credit.number_of_hours_display, 4, places=2)
        self.assertEqual(
            (credit.date_from, credit.his_plan_by, credit.date_to),
            (date(2027, 3, 22), date(2027, 4, 6), date(2027, 4, 21)),
        )
        self.assertEqual(credit.his_week_id, self._week(monday=WEEK_B))
        self.assertAlmostEqual(credit.his_remaining_hours, 4, places=2)

    def test_rest_day_credit_origin(self):
        self._request()
        self._work_saturday()
        self._run_weeks()
        with freeze_time(MONDAY_AFTER_A):
            self._week(monday=WEEK_A).with_user(self.head_user).action_his_validate()
        credit = self._credits()
        self.assertEqual(credit.his_origin, "rest_day")
        self.assertAlmostEqual(credit.number_of_hours_display, 4, places=2)

    def test_leave_created_from_request_date(self):
        self._validated_b(recovery_date=date(2027, 3, 24))
        leave = self._recovery_leaves()
        self.assertEqual(len(leave), 1)
        self.assertEqual(leave.state, "validate")
        self.assertEqual(leave.request_date_from, date(2027, 3, 24))
        self.assertAlmostEqual(leave.number_of_hours, 4, places=2)
        self.assertAlmostEqual(self._credits().his_remaining_hours, 0, places=2)

    def test_past_request_date_falls_back_to_manager(self):
        self._validated_b(recovery_date=date(2027, 3, 22), validate_at="2027-03-23 09:00:00")
        self.assertFalse(self._recovery_leaves())
        self.assertIn(self.manager_user, self._credits().activity_ids.user_id)

    def test_employee_cannot_self_request_recovery(self):
        self._validated_b()
        with self.assertRaises(AccessError):
            self.env["hr.leave"].with_user(self.employee_user).create(
                {
                    "employee_id": self.employee.id,
                    "holiday_status_id": self.recovery_type.id,
                    "request_date_from": date(2027, 3, 29),
                    "request_date_to": date(2027, 3, 29),
                }
            )

    def test_manager_plans_recovery(self):
        self._validated_b()
        credit = self._credits()
        self.assertTrue(credit.with_user(self.manager_user).read(["his_remaining_hours"]))
        with freeze_time(VALIDATION_B):
            self._plan(credit, date(2027, 3, 29), 2)
        self.assertEqual(self._recovery_leaves().state, "validate")
        self.assertAlmostEqual(credit.his_remaining_hours, 2, places=2)

    def test_cannot_plan_after_take_by_or_beyond_balance(self):
        self._validated_b()
        credit = self._credits()
        with freeze_time(VALIDATION_B):
            with self.assertRaises(UserError):
                self._plan(credit, date(2027, 4, 30), 2)
            with self.assertRaises(UserError):
                self._plan(credit, date(2027, 3, 29), 6)

    def test_other_manager_cannot_plan(self):
        self._validated_b()
        with freeze_time(VALIDATION_B), self.assertRaises(AccessError):
            self._plan(self._credits(), date(2027, 3, 29), 2, user=self.attendance_user)

    # --- Relances et derogation (Δ3, Δ5, Δ6) --------------------------------------

    def test_day7_reminder_once(self):
        self._validated_b()
        with freeze_time("2027-03-29 06:00:00"):
            self.Allocation._cron_his_recovery()
            self.Allocation._cron_his_recovery()
        credit = self._credits()
        self.assertTrue(credit.his_reminded)
        self.assertEqual(len(credit.activity_ids.filtered(lambda a: a.user_id == self.manager_user)), 1)

    def test_employee_reminded_day_before(self):
        self._validated_b(recovery_date=date(2027, 3, 24))
        with freeze_time("2027-03-23 06:00:00"):
            self.Allocation._cron_his_recovery()
        self.assertIn(self.employee_user, self._recovery_leaves().activity_ids.user_id)

    def test_day31_goes_to_director(self):
        self._validated_b()
        with freeze_time("2027-04-22 06:00:00"):
            self.Allocation._cron_his_recovery()
        credit = self._credits()
        self.assertEqual(credit.his_derogation, "asked")
        self.assertIn(self.env.company._his_hr_user("director"), credit.activity_ids.user_id)

    def test_manager_asks_derogation(self):
        self._validated_b()
        credit = self._credits()
        credit.with_user(self.manager_user).action_his_ask_derogation()
        self.assertEqual(credit.his_derogation, "asked")

    def _decide(self, credit, **vals):
        return (
            self.env["his.hr.recovery.derogation"]
            .with_user(self.director_user)
            .create({"allocation_id": credit.id, **vals})
            .action_confirm()
        )

    def test_director_postpones(self):
        self._validated_b()
        credit = self._credits()
        credit.with_user(self.manager_user).action_his_ask_derogation()
        with freeze_time("2027-04-22 06:00:00"):
            self._decide(credit, decision="postpone", date=date(2027, 5, 15))
        self.assertEqual((credit.his_derogation, credit.date_to), ("postponed", date(2027, 5, 15)))

    def test_director_imposes_date(self):
        self._validated_b()
        credit = self._credits()
        credit.with_user(self.manager_user).action_his_ask_derogation()
        with freeze_time("2027-04-22 06:00:00"):
            self._decide(credit, decision="impose", date=date(2027, 4, 26), hours=4)
        self.assertEqual(credit.his_derogation, "imposed")
        self.assertEqual(self._recovery_leaves().request_date_from, date(2027, 4, 26))

    def test_director_pays(self):
        self._validated_b()
        credit = self._credits()
        credit.with_user(self.manager_user).action_his_ask_derogation()
        with freeze_time("2027-04-22 06:00:00"):
            self._decide(credit, decision="pay")
        self.assertEqual(credit.his_derogation, "paid")
        self.assertAlmostEqual(credit.his_paid_hours, 4, places=2)
        self.assertEqual(credit.his_paid_date, date(2027, 4, 22))
        self.assertAlmostEqual(credit.his_remaining_hours, 0, places=2)

    def test_only_director_decides_derogation(self):
        self._validated_b()
        credit = self._credits()
        credit.with_user(self.manager_user).action_his_ask_derogation()
        for user in (self.head_user, self.manager_user):
            with self.assertRaises(AccessError):
                self.env["his.hr.recovery.derogation"].with_user(user).create(
                    {"allocation_id": credit.id, "decision": "pay"}
                ).action_confirm()

    # --- Revue : portes natives de hr_holidays ------------------------------------

    def test_employee_cannot_create_own_credit(self):
        Allocation = self.Allocation.with_user(self.employee_user)
        with self.assertRaises(AccessError):
            Allocation.create(
                {
                    "name": "Mine",
                    "employee_id": self.employee.id,
                    "holiday_status_id": self.recovery_type.id,
                    "number_of_days": 3,
                    "his_origin": "overtime",
                    "his_paid_hours": 24,
                    "his_paid_date": date(2027, 3, 10),
                }
            )

    def test_manager_cannot_edit_a_credit(self):
        self._validated_b()
        credit = self._credits()
        for vals in ({"number_of_days": 5}, {"date_to": date(2027, 6, 30)}, {"his_paid_hours": 4}):
            with self.subTest(vals), self.assertRaises(AccessError), self.cr.savepoint():
                credit.with_user(self.manager_user).write(vals)

    def test_leave_cannot_become_recovery(self):
        unpaid = self.env.ref("his_hr_leave.leave_type_unpaid")
        self._validated_b()
        leave = (
            self.env["hr.leave"]
            .with_user(self.employee_user)
            .create(
                {
                    "employee_id": self.employee.id,
                    "holiday_status_id": unpaid.id,
                    "request_date_from": date(2027, 3, 29),
                    "request_date_to": date(2027, 3, 29),
                }
            )
        )
        with self.assertRaises(AccessError):
            leave.with_user(self.employee_user).write({"holiday_status_id": self.recovery_type.id})
        with self.assertRaises(AccessError):
            self.env["hr.leave"].with_user(self.employee_user).with_context(
                leave_fast_create=True, default_holiday_status_id=self.recovery_type.id
            ).create(
                {
                    "employee_id": self.employee.id,
                    "request_date_from": date(2027, 3, 30),
                    "request_date_to": date(2027, 3, 30),
                }
            )

    def test_recovery_day_not_edited_by_hand(self):
        self._validated_b(recovery_date=date(2027, 3, 24))
        leave = self._recovery_leaves()
        with self.assertRaises(AccessError):
            leave.with_user(self.manager_user).write({"request_hour_to": 16})
        cancel = self.env["hr.holidays.cancel.leave"].with_user(self.employee_user).create({"leave_id": leave.id})
        with self.assertRaises(AccessError):
            cancel.action_cancel_leave()

    def test_director_sees_the_credits(self):
        self._validated_b()
        self.env.invalidate_all()
        self.assertIn(self._credits(), self.Allocation.with_user(self.director_user).search([]))

    def test_second_payment_refused(self):
        self._validated_b()
        credit = self._credits()
        credit.with_user(self.manager_user).action_his_ask_derogation()
        with freeze_time("2027-04-22 06:00:00"):
            self._decide(credit, decision="pay")
            credit.sudo().his_derogation = "asked"
            with self.assertRaises(UserError):
                self._decide(credit, decision="pay")

    def test_plan_only_a_recovery_credit_with_positive_hours(self):
        self._validated_b()
        annual = self.Allocation.sudo().create(
            {
                "name": "Annual",
                "employee_id": self.employee.id,
                "holiday_status_id": self.env.ref("his_hr_leave.leave_type_annual").id,
                "number_of_days": 5,
            }
        )
        with freeze_time(VALIDATION_B):
            with self.assertRaises(UserError):
                self._plan(annual, date(2027, 3, 29), 2)
            with self.assertRaises(UserError):
                self._plan(self._credits(), date(2027, 3, 29), 0)
