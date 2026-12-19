"""Suites de la revue des heures supplementaires (2026-12-19) : reglages a 0,
boutons visibles a qui peut s'en servir, retrait d'une demande, delai de
regularisation, explication figee, recuperation (heures, solde, report)."""

from datetime import date

from lxml import etree
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import freeze_time

from .test_overtime_week import OvertimeWeekCase
from .test_recovery import TestRecovery

FRIDAY = date(2027, 3, 12)


class TestOvertimeFollowups(OvertimeWeekCase):
    def test_settings_store_zero(self):
        self.env["res.config.settings"].create(
            {
                "his_hr_overtime_notice_hours": 0,
                "his_hr_overtime_decision_lead_hours": 0,
                "his_hr_overtime_recurring_months": 0,
            }
        ).execute()
        param = self.env["hr.leave"]._his_param
        self.assertEqual(param("overtime_notice_hours", 24), 0)
        self.assertEqual(param("overtime_decision_lead_hours", 4), 0)
        self.assertEqual(param("overtime_recurring_months", 3), 0)
        # Sans delai de prevenance, demain matin se demande encore.
        self.assertTrue(self._request(day=date(2027, 3, 10), hours=2, approve=False))

    def test_consent_buttons_only_for_the_one_who_agrees(self):
        request = self._request(counterpart="recovery")
        self.assertTrue(request.with_user(self.employee_user).his_can_consent)
        self.assertFalse(request.with_user(self.head_user).his_can_consent)
        arch = self.env["his.hr.overtime.request"].get_views([(False, "form")])["views"]["form"]["arch"]
        for name in ("action_his_agree", "action_his_decline"):
            button = etree.fromstring(arch).xpath("//button[@name='%s']" % name)[0]
            self.assertIn("not his_can_consent", button.get("invisible"))

    def test_requester_withdraws_waiting_request(self):
        request = self._request(day=date(2027, 3, 16), hours=4, approve=False)
        with self.assertRaises(AccessError):
            request.with_user(self.head_user).action_his_withdraw()
        request.with_user(self.manager_user).action_his_withdraw()
        self.assertEqual(request.state, "withdrawn")
        self.assertFalse(request.activity_ids)
        # Ses heures ne comptent plus dans le plafond de la semaine.
        self.assertTrue(self._request(day=date(2027, 3, 20), hours=8, approve=False))  # samedi : 4 + 8 > 8 sinon
        with self.assertRaises(UserError):
            self._request(day=date(2027, 3, 18), hours=1).with_user(self.manager_user).action_his_withdraw()

    def test_emergency_deadline_next_working_day(self):
        with freeze_time("2027-03-12 09:00:00"):  # vendredi
            request = (
                self.env["his.hr.overtime.request"]
                .with_user(self.manager_user)
                .create(
                    {
                        "employee_id": self.employee.id,
                        "date": FRIDAY,
                        "time_start": 17.0,
                        "hours": 2,
                        "kind": "emergency",
                        "reason_id": self.reason.id,
                    }
                )
            )
        deadline = request.activity_ids.filtered(lambda a: a.user_id == self.head_user).date_deadline
        self.assertEqual(deadline, date(2027, 3, 15))  # lundi, pas samedi

    def test_explanation_frozen_after_decision(self):
        self._request(hours=2)
        self._work_saturday()
        self._run_weeks()
        week = self._week()
        self.assertEqual(week.deviation_state, "to_answer")
        week.with_user(self.manager_user).deviation_comment = "Exam room left open"
        week.with_user(self.manager_user).action_his_justify()
        with self.assertRaises(AccessError):
            week.with_user(self.manager_user).deviation_comment = "Something else"

    def test_native_approve_buttons_hidden(self):
        for xmlid in (
            "hr_attendance.view_attendance_tree",
            "hr_attendance.hr_attendance_view_form",
            "hr_attendance.view_attendance_tree_management",
        ):
            view = self.env.ref(xmlid)
            arch = self.env["hr.attendance"].get_views([(view.id, view.type)])["views"][view.type]["arch"]
            buttons = etree.fromstring(arch).xpath(
                "//button[@name='action_approve_overtime' or @name='action_refuse_overtime'"
                " or @name='action_approve' or @name='action_refuse']"
            )
            self.assertTrue(buttons, xmlid)
            for button in buttons:
                self.assertEqual(button.get("invisible"), "1", "%s %s" % (xmlid, button.get("name")))


class TestRecoveryFollowups(OvertimeWeekCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.recovery_type = cls.env.ref("his_hr_time.leave_type_recovery")
        cls.Allocation = cls.env["hr.leave.allocation"]

    # Les aides de TestRecovery, sans rejouer ses tests.
    _validated_b = TestRecovery._validated_b
    _credits = TestRecovery._credits
    _plan = TestRecovery._plan
    _decide = TestRecovery._decide

    def test_postpone_not_earlier(self):
        self._validated_b()
        credit = self._credits()
        credit.with_user(self.manager_user).action_his_ask_derogation()
        with self.assertRaises(UserError):
            self._decide(credit, decision="postpone", date=date(2027, 4, 1))  # avant le 21 avril
        self.assertEqual(credit.his_derogation, "asked")

    def test_paid_before_deadline_ends_the_credit(self):
        self._validated_b()
        credit = self._credits()
        credit.with_user(self.manager_user).action_his_ask_derogation()
        with freeze_time("2027-04-01 06:00:00"):  # avant l'echeance du 21 avril
            self._decide(credit, decision="pay")
        self.assertAlmostEqual(credit.his_remaining_hours, 0, places=2)
        # Le tableau de bord natif ne montre plus ces heures apres le jour du paiement.
        self.assertEqual(credit.date_to, date(2027, 4, 1))

    def test_leave_must_count_the_planned_hours(self):
        self._validated_b()
        credit = self._credits()
        long_day = self._calendar("Long Tuesday", (1, 10, 18))
        self.env["his.hr.shift.change"].with_user(self.manager_user).create(
            {
                "kind": "schedule",
                "employee_id": self.employee.id,
                "calendar_id": long_day.id,
                "date_from": date(2027, 3, 30),
                "date_to": date(2027, 3, 30),
            }
        )
        # 10 h - 14 h sur l'horaire du jour ; le conge natif n'en compterait que 3 (pause de midi).
        with self.assertRaises(UserError):
            self._plan(credit, date(2027, 3, 30), 4)
        self.assertAlmostEqual(credit.his_remaining_hours, 4, places=2)
