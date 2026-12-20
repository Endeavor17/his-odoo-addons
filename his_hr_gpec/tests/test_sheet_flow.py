from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisGpecCase


@tagged("post_install", "-at_install")
class TestSheetFlow(HisGpecCase):
    def setUp(self):
        super().setUp()
        self._ev(self.employee)
        self.gpec = self._prepared()
        self.gpec.with_user(self.talent_user).action_launch()
        self.sheet = self._sheet(self.gpec, self.dept_a)

    def test_ready_needs_potential_and_category(self):
        with self.assertRaises(UserError):
            self._as(self.sheet, self.talent_user).action_ready()

    def test_ready_tasks_manager(self):
        self._fill(self.gpec)
        self._as(self.sheet, self.talent_user).action_ready()
        acts = self.sheet.sudo().activity_ids
        self.assertEqual(acts.user_id, self.manager_user)
        self.assertEqual(str(acts.date_deadline), "2027-05-15")

    def test_submit_needs_calibration_date(self):
        self._fill(self.gpec)
        self._as(self.sheet, self.talent_user).action_ready()
        with self.assertRaises(UserError):
            self._as(self.sheet, self.talent_user).action_submit()

    def test_validate_batch(self):
        self.other_emp.department_id = self.dept_b
        self._ev(self.other_emp)
        self.gpec.with_user(self.talent_user).action_prepare()
        self._fill(self.gpec)
        sheets = self._sheet(self.gpec, self.dept_a) | self._sheet(self.gpec, self.dept_b)
        for sheet in sheets:
            self._to_step(sheet, "validation")
        self._as(sheets, self.talent_user)
        with self.assertRaises(AccessError):
            sheets.with_user(self.talent_user).action_validate()
        sheets.with_user(self.head_user).action_validate()
        self.assertEqual(set(sheets.mapped("state")), {"decision"})
        self.assertEqual(len(sheets.sudo().activity_ids.filtered(lambda a: a.user_id == self.director_user)), 2)
        self.assertTrue(self.sheet.sudo().table_line_ids)

    def test_return_to_calibration(self):
        self._fill(self.gpec)
        self._to_step(self.sheet, "validation")
        wiz = (
            self.env["his.hr.gpec.sheet.return"]
            .with_user(self.head_user)
            .create({"sheet_id": self.sheet.id, "reason": "Too many stars"})
        )
        wiz.action_confirm()
        self.assertEqual(self.sheet.state, "calibration")
        self.assertIn("Too many stars", self.sheet.return_reasons)
        self.assertFalse(any("Too many stars" in (m.body or "") for m in self.sheet.sudo().message_ids))
        self.assertEqual(self.sheet.sudo().activity_ids.user_id, self.talent_user)

    def test_director_runs_hr_team(self):
        head_emp = self._emp_of(self.head_user)
        self._ev(head_emp)
        self.gpec.with_user(self.talent_user).action_prepare()
        self._fill(self.gpec)
        hr = self._sheet(self.gpec, kind="hr")
        with self.assertRaises(AccessError):
            self._as(hr, self.talent_user).action_ready()
        self._to_step(hr, "decision")
        self.assertEqual(hr.state, "decision")

    def test_sheet_write_guard(self):
        with self.assertRaises(AccessError):
            self._as(self.sheet, self.talent_user).write({"state": "done"})
        self._as(self.sheet, self.talent_user).write({"calibration_notes": "ok"})
        with self.assertRaises(AccessError):
            self._as(self.sheet, self.director_user).write({"calibration_notes": "no"})

    def test_close_needs_all_done(self):
        with self.assertRaises(UserError):
            self.gpec.with_user(self.talent_user).action_close()
