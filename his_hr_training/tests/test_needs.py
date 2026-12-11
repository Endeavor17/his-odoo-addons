from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisTrainingCase


@tagged("post_install", "-at_install")
class TestNeeds(HisTrainingCase):
    def _activities(self, record, user):
        return record.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def test_employee_proposes_manager_validates(self):
        Need = self.env["his.hr.training.need"]
        need = Need.with_user(self.employee_user).create(
            {"name": "Excel", "employee_id": self.employee.id, "theme_id": self.theme.id}
        )
        self.assertEqual(need.state, "proposed")
        self.assertEqual(need.source, "employee")
        self.assertTrue(self._activities(need, self.manager_user))
        with self.assertRaises(AccessError):
            Need.with_user(self.employee_user).create({"name": "Excel", "employee_id": self.teacher.id})
        with self.assertRaises(AccessError):
            need.with_user(self.employee_user).action_validate()
        need.with_user(self.manager_user).action_validate()
        self.assertEqual(need.state, "open")
        by_manager = Need.with_user(self.manager_user).create({"name": "Word", "employee_id": self.teacher.id})
        self.assertEqual((by_manager.state, by_manager.source), ("open", "manager"))
        # Une fiche neuve part du salarie lui-meme ; un responsable choisit la personne.
        self.assertEqual(
            Need.with_user(self.employee_user).default_get(["employee_id"])["employee_id"], self.employee.id
        )
        self.assertFalse(Need.with_user(self.manager_user).default_get(["employee_id"]).get("employee_id"))

    def test_job_request_training_creates_need(self):
        req = (
            self.env["his.hr.job.request"]
            .with_user(self.manager_user)
            .create({"job_title": "Archivist", "reason": "replacement", "logistics": "-"})
        )
        req.action_submit()
        req.with_user(self.head_user).action_check_plan()
        req.with_user(self.director_user).write({"decision": "training", "decision_note": "<p>Train Sara</p>"})
        req.with_user(self.director_user).action_decide()
        needs = self.env["his.hr.training.need"].search([("job_request_id", "=", req.id)])
        self.assertEqual(len(needs), 1)
        self.assertEqual((needs.source, needs.state, needs.name), ("job_request", "open", "Archivist"))
        req.sudo()._his_training_need()
        self.assertEqual(self.env["his.hr.training.need"].search_count([("job_request_id", "=", req.id)]), 1)

    def test_skill_gap_refresh(self):
        stype = self.env["hr.skill.type"].create(
            {
                "name": "Office (test)",
                "skill_ids": [(0, 0, {"name": "Excel (test)"})],
                "skill_level_ids": [
                    (0, 0, {"name": "Beginner", "level_progress": 40}),
                    (0, 0, {"name": "Expert", "level_progress": 80}),
                ],
            }
        )
        skill = stype.skill_ids
        low = stype.skill_level_ids.filtered(lambda lvl: lvl.level_progress == 40)
        high = stype.skill_level_ids - low
        self.staff_job.job_skill_ids = [
            (0, 0, {"skill_type_id": stype.id, "skill_id": skill.id, "skill_level_id": high.id})
        ]
        self.employee.employee_skill_ids = [
            (0, 0, {"skill_type_id": stype.id, "skill_id": skill.id, "skill_level_id": low.id})
        ]
        Need = self.env["his.hr.training.need"].with_user(self.training_user)
        # Sara (niveau 40 < 80) et sa responsable (meme poste, competence absente).
        self.assertEqual(Need.action_refresh_skill_gaps(), 2)
        need = Need.search([("source", "=", "skill_gap"), ("employee_id", "=", self.employee.id)])
        self.assertEqual(need.skill_id, skill)
        self.assertEqual(Need.action_refresh_skill_gaps(), 0)

    def test_training_action_creates_need(self):
        Action = self.env["his.hr.development.action"].with_user(self.talent_user)
        action = Action.create(
            {"employee_id": self.employee.id, "kind": "training", "name": "Excel course", "theme_id": self.theme.id}
        )
        self.assertTrue(action.need_id)
        self.assertEqual(action.need_id.source, "development")
        self.assertEqual(action.need_id.development_action_id, action)
        coaching = Action.create({"employee_id": self.employee.id, "kind": "coaching", "name": "Coach"})
        self.assertFalse(coaching.need_id)
        with self.assertRaises(UserError):
            Action.create({"employee_id": self.employee.id, "kind": "training", "name": "No theme"})

    def test_development_action_visibility(self):
        Action = self.env["his.hr.development.action"].with_user(self.talent_user)
        own = Action.create({"employee_id": self.employee.id, "kind": "coaching", "name": "Coach"})
        other = Action.create({"employee_id": self.teacher.id, "kind": "coaching", "name": "Coach"})
        own.with_user(self.employee_user).read(["name"])
        with self.assertRaises(AccessError):
            other.with_user(self.employee_user).read(["name"])
        with self.assertRaises(AccessError):
            own.with_user(self.manager_user).read(["name"])
        owned = Action.create(
            {"employee_id": self.employee.id, "kind": "mentoring", "name": "Mentor", "owner_id": self.manager_user.id}
        )
        owned.with_user(self.manager_user).read(["name"])

    def test_development_action_due_reminder(self):
        Action = self.env["his.hr.development.action"].with_user(self.talent_user)
        due = Action.create(
            {"employee_id": self.employee.id, "kind": "coaching", "name": "Coach", "due_date": "2027-03-09"}
        )
        done = Action.create(
            {"employee_id": self.employee.id, "kind": "coaching", "name": "Old", "due_date": "2027-03-08"}
        )
        done.action_done()
        Model = self.env["his.hr.development.action"]
        Model._his_cron_due()
        Model._his_cron_due()
        self.assertEqual(len(self._activities(due, self.talent_user)), 1)
        self.assertFalse(self._activities(done, self.talent_user))

    def test_vacataire_left_out_of_training_needs(self):
        stype = self.env["hr.skill.type"].create(
            {
                "name": "Office (vac test)",
                "skill_ids": [(0, 0, {"name": "Word (vac test)"})],
                "skill_level_ids": [(0, 0, {"name": "Expert", "level_progress": 80})],
            }
        )
        self.staff_job.job_skill_ids = [
            (
                0,
                0,
                {"skill_type_id": stype.id, "skill_id": stype.skill_ids.id, "skill_level_id": stype.skill_level_ids.id},
            )
        ]
        self.employee.current_version_id.contract_type_id = self.env.ref("his_hr_base.contract_type_dz_vacataire")
        Need = self.env["his.hr.training.need"].with_user(self.training_user)
        Need.action_refresh_skill_gaps()
        gaps = Need.search([("source", "=", "skill_gap"), ("skill_id", "=", stype.skill_ids.id)])
        self.assertIn(self.manager_emp, gaps.employee_id, "the staff on the same post still get their need")
        self.assertNotIn(self.employee, gaps.employee_id)
