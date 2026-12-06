from odoo.tests import tagged

from .common import HisSpaceCase


@tagged("post_install", "-at_install")
class TestTodo(HisSpaceCase):
    def test_todo_lists_own_hr_tasks_only(self):
        req = self._request()
        mine = self._task(req, self.manager_user)
        self._task(self.env["res.partner"].create({"name": "Outside HR"}), self.manager_user)
        self._task(req, self.talent_user)
        self.assertEqual(self._todo(self.manager_user), mine)

    def test_kind_label(self):
        leave = self._leave()
        campaign = self._campaign(self._staff(1, self.dept_a))
        kinds = {
            self._task(leave, self.manager_user).his_hr_kind,
            self._task(campaign, self.manager_user).his_hr_kind,
            self._task(self._request(), self.manager_user).his_hr_kind,
        }
        self.assertEqual(kinds, {"Time off", "Rate my team", "Mobility"})

    def test_team_result_alert_listed(self):
        """L'alerte « formation managériale » d'une equipe en rouge va a la Formation."""
        campaign = self._campaign(self._staff(1, self.dept_a))
        result = self.env["his.hr.qvp.team.result"].create(
            {"campaign_id": campaign.id, "department_id": self.dept_a.id}
        )
        task = self._task(result, self.training_user)
        self.assertEqual(task.his_hr_kind, "Team result")
        self.assertEqual(self._todo(self.training_user), task)

    def test_manager_sees_own_and_team_tasks(self):
        """Une responsable est aussi salariee : sa propre tache et celles de l'equipe."""
        own = self._task(self._request(), self.manager_user, "My own anomaly")
        leave = self._leave()
        approval = leave.sudo().activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        self.assertTrue(approval)
        self.assertEqual(self._todo(self.manager_user), own | approval)

    def test_open_leave_as_manager(self):
        leave = self._leave()
        approval = leave.sudo().activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        action = approval.with_user(self.manager_user).action_his_open()
        self.assertEqual((action["res_model"], action["res_id"]), ("hr.leave", leave.id))

    def test_open_training_registration_light_form(self):
        reg = self._register(self._ready(), self.employee)
        task = self._task(reg, self.manager_user)
        action = task.with_user(self.manager_user).action_his_open()
        self.assertEqual(action["res_model"], "event.registration")
        self.assertEqual(action["views"][0][0], reg.with_user(self.manager_user).get_formview_id())

    def test_open_rate_my_team(self):
        campaign = self._campaign(self._staff(1, self.dept_a))
        task = campaign.sudo().activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        self.assertTrue(task)
        action = task.with_user(self.manager_user).action_his_open()
        self.assertEqual(action["id"], self.env.ref("his_hr_qvp.action_his_qvp_rating").id)

    def test_open_unreadable_record_falls_back(self):
        """Une tache sur une fiche salarie illisible pour une salariee : la fiche de la tache."""
        task = self._task(self.manager_emp, self.employee_user)
        action = task.with_user(self.employee_user).action_his_open()
        self.assertEqual(action["res_model"], "mail.activity")
