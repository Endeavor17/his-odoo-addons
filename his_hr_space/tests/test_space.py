from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisSpaceCase


@tagged("post_install", "-at_install")
class TestSpace(HisSpaceCase):
    def _space(self, user=None):
        user = user or self.employee_user
        self.env.invalidate_all()
        return self.env["his.hr.space"].with_user(user).create({})

    def test_balance_and_pending(self):
        leave = self._leave()
        space = self._space()
        self.assertTrue(space.has_employee)
        self.assertEqual(space.annual_available, 9)
        self.assertEqual(space.annual_allocated, 10)
        self.assertEqual(space.manager_name, self.manager_emp.name)
        self.assertEqual(space.pending_count, 1)
        self.assertEqual(space.leave_ids, leave)

    def test_only_own_requests(self):
        self.env["hr.leave.allocation"].create(
            {
                "employee_id": self.manager_emp.id,
                "holiday_status_id": self.annual.id,
                "number_of_days": 5,
                "date_from": "2027-01-01",
                "date_to": "2027-12-31",
            }
        ).action_approve()
        self._leave(user=self.manager_user, employee=self.manager_emp)
        need = (
            self.env["his.hr.training.need"]
            .with_user(self.employee_user)
            .create({"name": "Excel", "employee_id": self.employee.id, "theme_id": self.theme.id})
        )
        request = self._request()
        space = self._space()
        self.assertFalse(space.leave_ids)
        self.assertEqual(space.need_ids, need)
        self.assertEqual(space.mobility_ids, request)

    def test_tasks_are_todo_list(self):
        self._task(self._request(), self.employee_user)
        self._task(self.env["res.partner"].create({"name": "Outside HR"}), self.employee_user)
        space = self._space()
        self.assertEqual(space.activity_ids, self._todo(self.employee_user))
        self.assertEqual(len(space.activity_ids), 1)

    def test_qvp_row(self):
        staff = self._staff(1, self.dept_a)
        campaign = self._campaign(staff)
        space = self._space(staff.user_id)
        self.assertTrue(space.qvp_label)
        inp = self._answer_of(campaign, staff).sudo().user_input_id
        self.assertTrue(space.action_his_answer_qvp()["url"].endswith(inp.get_start_url()))
        campaign._his_close()
        self.assertFalse(self._space(staff.user_id).qvp_label)

    def test_qvp_row_gone_once_answered(self):
        staff = self._staff(1, self.dept_a)
        campaign = self._campaign(staff)
        self._reply(self._answer_of(campaign, staff))
        self.assertFalse(self._space(staff.user_id).qvp_label)

    def test_no_employee(self):
        user = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Sans fiche",
                    "login": "nofile@his.test",
                    "group_ids": [(6, 0, self.env.ref("his_hr_leave.group_hr_employee").ids)],
                }
            )
        )
        space = self._space(user)
        self.assertFalse(space.has_employee)
        self.assertFalse(space.activity_ids)

    def test_other_users_space_denied(self):
        space = self._space()
        other = self._staff(1, self.dept_a).user_id
        with self.assertRaises(AccessError):
            space.with_user(other).read(["employee_name"])

    def test_open_action(self):
        action = self.env.ref("his_hr_space.action_server_his_space").with_user(self.employee_user).run()
        self.assertEqual(action["res_model"], "his.hr.space")
        self.assertEqual(self.env["his.hr.space"].browse(action["res_id"]).create_uid, self.employee_user)

    def test_open_action_belongs_to_its_menu(self):
        """Page d'arrivee : le client web retrouve le menu par l'id de l'action. Sans id, la barre garde
        l'application ouverte avant dans l'onglet, meme celle d'un autre compte (remarque du 2026-12-22)."""
        action = self.env["his.hr.space"].with_user(self.employee_user).action_his_open()
        self.assertEqual(action.get("id"), self.env.ref("his_hr_space.menu_his_space_root").sudo().action.id)

    def test_mascot_read_skips_the_other_cards(self):
        """La mascotte cree Mon espace et lit le solde : sans payer les cartes de l'equipe."""
        Space = type(self.env["his.hr.space"])
        boom = AssertionError("card computed for a balance read")
        with (
            patch.object(Space, "_compute_out", side_effect=boom),
            patch.object(Space, "_compute_upcoming", side_effect=boom),
            patch.object(Space, "_compute_announcements", side_effect=boom),
            patch.object(Space, "_compute_welcome", side_effect=boom),
        ):
            self.assertEqual(self._space().annual_available, 10)
