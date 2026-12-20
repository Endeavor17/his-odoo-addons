from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisGpecCase

MODELS = (
    "his.hr.gpec.campaign",
    "his.hr.gpec.sheet",
    "his.hr.gpec.review",
    "his.hr.gpec.action",
    "his.hr.gpec.table.line",
)


@tagged("post_install", "-at_install")
class TestAccess(HisGpecCase):
    def setUp(self):
        super().setUp()
        self.employee.sudo().contract_date_end = "2027-12-31"
        self._ev(self.employee, incentive="financial", renewal="end")
        self.head_emp = self._emp_of(self.head_user)
        self._ev(self.head_emp)
        self.manager_emp.department_id = self.dept_a
        self._ev(self.manager_emp)
        self.gpec = self._prepared()
        self.review = self._review(self.gpec, self.employee)
        self.env["his.hr.gpec.action"].with_user(self.talent_user).create(
            {"review_id": self.review.id, "kind": "coaching", "name": "Coach"}
        )
        self.review.with_user(self.talent_user).write({"opinion": "Promising", "potential": "high"})
        self.sheet = self._sheet(self.gpec, self.dept_a)
        self.gpec.action_refresh_table()

    def _count(self, user, model, domain=None):
        self.env.invalidate_all()
        return self.env[model].with_user(user).search_count(domain or [])

    def test_employee_reads_nothing(self):
        for model in MODELS:
            with self.assertRaises(AccessError):
                self.env[model].with_user(self.employee_user).search([])

    def test_manager_reads_own_department_from_calibration(self):
        self.assertEqual(self._count(self.manager_user, "his.hr.gpec.review"), 0)
        self.sheet.state = "calibration"
        self.assertEqual(self._count(self.manager_user, "his.hr.gpec.review"), 1)
        self.assertEqual(
            self._count(self.manager_user, "his.hr.gpec.review", [("employee_id", "=", self.manager_emp.id)]), 0
        )
        self.assertEqual(self._count(self.receiving_user, "his.hr.gpec.review"), 0)
        mine = self._as(self.review, self.manager_user)
        self.assertEqual(mine.potential, "high")
        for field in ("opinion", "test_score", "eval_renewal", "open_action_ids", "previous_category_id"):
            with self.assertRaises(AccessError):
                mine.read([field])
        self.assertEqual(
            self.env["his.hr.gpec.action"].with_user(self.manager_user).search([]).mapped("kind"), ["coaching"]
        )
        with self.assertRaises(AccessError):
            self.env["his.hr.gpec.table.line"].with_user(self.manager_user).search([])

    def test_o2m_actions_filtered(self):
        self.sheet.state = "calibration"
        self.env.invalidate_all()
        kinds = self.review.with_user(self.manager_user).action_ids.mapped("kind")
        self.assertEqual(kinds, ["coaching"])

    def test_manager_sees_decisions_after_done(self):
        self.sheet.state = "decision"
        self.env["his.hr.gpec.decision"].with_user(self.director_user).create(
            {"sheet_id": self.sheet.id, "kind": "other", "name": "Plan"}
        )
        self.assertEqual(self._count(self.manager_user, "his.hr.gpec.decision"), 0)
        self.sheet.state = "done"
        self.assertEqual(self._count(self.manager_user, "his.hr.gpec.decision"), 1)

    def test_hr_staff_blind_on_hr_team(self):
        hidden = self.gpec.sudo().review_ids.filtered(lambda r: r.sheet_id.director_run)
        lines = self.gpec.sudo().table_line_ids.filtered(lambda r: r.sheet_id.director_run)
        blind = [("id", "in", hidden.ids)]
        for user in (self.talent_user, self.head_user):
            self.assertEqual(self._count(user, "his.hr.gpec.sheet", [("director_run", "=", True)]), 0)
            self.assertEqual(self._count(user, "his.hr.gpec.review", blind), 0)
            self.assertEqual(self._count(user, "his.hr.gpec.table.line", [("id", "in", lines.ids)]), 0)
            self.assertEqual(self._count(user, "his.hr.gpec.action", [("review_id", "in", hidden.ids)]), 0)
            self.assertEqual(self._count(user, "his.hr.gpec.review", [("sheet_id.director_run", "=", False)]), 1)
        self.assertEqual(self._count(self.director_user, "his.hr.gpec.review", blind), 2)
        self.assertEqual(
            self._count(self.director_user, "his.hr.gpec.table.line", [("id", "in", lines.ids)]), len(lines)
        )
        self.assertTrue(lines)

    def test_hr_not_own_review(self):
        talent_emp = self.env["hr.employee"].create({"name": "Tarik", "user_id": self.talent_user.id})
        forced = (
            self.env["his.hr.gpec.review"]
            .sudo()
            .create({"campaign_id": self.gpec.id, "sheet_id": self.sheet.id, "employee_id": talent_emp.id})
        )
        self.assertEqual(self._count(self.talent_user, "his.hr.gpec.review", [("id", "=", forced.id)]), 0)

    def test_payroll_training_admin_nothing(self):
        for user in (self.payroll_user, self.training_user, self.admin_user):
            for model in MODELS:
                with self.assertRaises(AccessError):
                    self.env[model].with_user(user).search([])

    def test_director_reads_all(self):
        self.assertEqual(self._count(self.director_user, "his.hr.gpec.review"), 3)
        self.assertEqual(self._as(self.review, self.director_user).opinion, "Promising")
