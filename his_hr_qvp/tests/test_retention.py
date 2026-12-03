from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisQvpCase


@tagged("post_install", "-at_install")
class TestRetention(HisQvpCase):
    def _case(self, employee=None):
        return self.env["his.hr.retention.case"].search([("employee_id", "=", (employee or self.employee).id)])

    def _closed_with(self, value=1, intention=None):
        campaign = self._campaign(self.employee)
        self._reply(self._answer_of(campaign, self.employee), value=value, intention=intention)
        campaign._his_close()
        return campaign

    def test_signals_open_case_and_inform_manager(self):
        self._closed_with(value=2, intention=2)
        case = self._case()
        self.assertEqual((case.origin, case.state), ("signals", "open"))
        self.assertEqual(set(case.signal_ids.mapped("kind")), {"qvp_red", "intention_low"})
        self.assertTrue(case.activity_ids.filtered(lambda a: a.user_id == self.talent_user))
        msg = self.env["mail.message"].search(
            [
                ("model", "=", case._name),
                ("res_id", "=", case.id),
                ("partner_ids", "in", self.manager_user.partner_id.ids),
            ]
        )
        self.assertTrue(msg)
        self.assertNotIn("red", msg.body.lower())
        self.assertNotIn("intention", msg.body.lower())

    def test_below_threshold_no_case(self):
        self._closed_with(value=2, intention=4)
        self.assertFalse(self._case())
        self.assertFalse(
            self.env["his.hr.retention.signal"].search([]).filtered(lambda s: s.case_id.employee_id == self.employee)
        )

    def test_other_signals_counted(self):
        campaign = self._campaign(self.employee)
        rating = self.env["his.hr.qvp.rating"].search([("campaign_id", "=", campaign.id)])
        rating.with_user(self.manager_user).write({"score": "1", "example": "Missed three deadlines."})
        for day in (1, 2, 3):
            self.env["his.hr.time.anomaly"].create(
                {"employee_id": self.employee.id, "work_date": date(2027, 3, day), "kind": "late", "state": "refused"}
            )
        campaign._his_close()
        self.assertEqual(set(self._case().signal_ids.mapped("kind")), {"satisfaction_low", "anomalies"})

    def test_retention_off_no_signals(self):
        self.env.company.his_hr_retention_enabled = False
        self._closed_with(value=1, intention=1)
        self.assertFalse(self._case())

    def test_no_second_case(self):
        self._closed_with(value=1, intention=1)
        april = self._campaign(self.employee, month=date(2027, 4, 1))
        self._reply(self._answer_of(april, self.employee), value=1, intention=1)
        april._his_close()
        self.assertEqual(len(self._case()), 1)

    def test_interview_solutions_create_actions_and_mobility_draft(self):
        self._closed_with(value=1, intention=1)
        case = self._case().with_user(self.talent_user)
        with self.assertRaises(UserError):
            case.action_record_interview()
        case.write(
            {
                "interview_date": date(2027, 4, 2),
                "summary": "Wants to move closer to teaching.",
                "solution_ids": [
                    (0, 0, {"kind": "mobility", "description": "Transfer to pedagogy"}),
                    (0, 0, {"kind": "training", "description": "Excel", "theme_id": self.theme.id}),
                ],
            }
        )
        case.action_record_interview()
        self.assertEqual(case.state, "interviewed")
        mobility, training = case.solution_ids.sorted(lambda s: s.kind != "mobility")
        self.assertEqual(
            (mobility.development_action_id.origin, mobility.development_action_id.kind), ("retention", "mobility")
        )
        request = mobility.mobility_request_id
        self.assertEqual((request.state, request.origin, request.kind), ("draft", "retention", "transfer"))
        self.assertEqual(training.development_action_id.need_id.state, "open")
        self.assertTrue(case.activity_ids.filtered(lambda a: a.user_id == self.head_user))

    def test_close_needs_actions_done(self):
        case = self.env["his.hr.retention.case"].with_user(self.talent_user).create({"employee_id": self.employee.id})
        case.write(
            {
                "interview_date": date(2027, 3, 10),
                "summary": "Fine.",
                "solution_ids": [(0, 0, {"kind": "coaching", "description": "Coaching"})],
            }
        )
        case.action_record_interview()
        with self.assertRaises(UserError):
            case.action_close()
        case.solution_ids.development_action_id.action_done()
        case.action_close()
        self.assertEqual(case.state, "closed")

    def test_manual_case_switch_off(self):
        self.env.company.write({"his_hr_qvp_enabled": False, "his_hr_retention_enabled": False})
        case = self.env["his.hr.retention.case"].with_user(self.talent_user).create({"employee_id": self.employee.id})
        self.assertEqual((case.origin, case.state), ("manual", "open"))
        with self.assertRaises(AccessError):
            self.env["his.hr.retention.case"].with_user(self.manager_user).create({"employee_id": self.employee.id})

    def test_manager_cannot_read_case(self):
        self._closed_with(value=1, intention=1)
        for user in (self.manager_user, self.employee_user, self.director_user):
            with self.assertRaises(AccessError):
                self.env["his.hr.retention.case"].with_user(user).search([])
        self.assertTrue(self.employee.with_user(self.talent_user).his_retention_open)

    def test_followup_gap_action(self):
        hiring = self._hiring(start=False)
        hiring.sudo().employee_id = self.employee
        followup = self.env["his.hr.followup"].create({"hiring_id": hiring.id, "months": 1, "respondent": "manager"})
        action = followup.with_user(self.talent_user).action_his_add_development_action()
        self.assertEqual(action["context"]["default_origin"], "followup")
        self.assertEqual(action["context"]["default_employee_id"], self.employee.id)
