"""Le monde des tests mobilite : celui de la formation (fige au 9 mars 2027),
deux departements, un poste cible avec des competences exigees."""

from datetime import date

from odoo.addons.his_hr_training.tests.common import HisTrainingCase

EFFECTIVE = date(2027, 4, 1)


class HisMobilityCase(HisTrainingCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Sinon la Responsable RH (qui implique Talent) recevrait les taches de Talent.
        cls.env.company.write(
            {
                "his_hr_talent_user_id": cls.talent_user.id,
                "his_hr_director_user_id": cls.director_user.id,
                "his_hr_mobility_window_start": False,
                "his_hr_mobility_window_end": False,
            }
        )
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        Employee = cls.env["hr.employee"]
        cls.receiving_user = Users.create(
            {
                "name": "Rachid Accueil",
                "login": "receiving.hr@his.test",
                "email": "receiving.hr@his.test",
                "group_ids": [
                    (6, 0, [cls.env.ref("base.group_user").id, cls.env.ref("his_hr_dossier.group_hr_team_manager").id])
                ],
            }
        )
        cls.receiving_emp = Employee.create({"name": "Rachid Accueil", "user_id": cls.receiving_user.id})
        Department = cls.env["hr.department"]
        cls.dept_a = Department.create({"name": "Informatique (test)", "manager_id": cls.manager_emp.id})
        cls.dept_b = Department.create({"name": "Accueil (test)", "manager_id": cls.receiving_emp.id})
        cls.employee.department_id = cls.dept_a
        cls.target_job = cls.env["hr.job"].create(
            {"name": "Coordinator (mobility test)", "department_id": cls.dept_b.id}
        )
        stype = cls.env["hr.skill.type"].create(
            {
                "name": "Office (mobility test)",
                "skill_ids": [(0, 0, {"name": "Excel (m)"}), (0, 0, {"name": "Word (m)"})],
                "skill_level_ids": [
                    (0, 0, {"name": "L30", "level_progress": 30}),
                    (0, 0, {"name": "L60", "level_progress": 60}),
                    (0, 0, {"name": "L80", "level_progress": 80}),
                ],
            }
        )
        cls.stype = stype
        cls.skill_a, cls.skill_b = stype.skill_ids.sorted("name")
        cls.levels = {lvl.level_progress: lvl for lvl in stype.skill_level_ids}
        cls.target_job.job_skill_ids = [
            (0, 0, {"skill_type_id": stype.id, "skill_id": cls.skill_a.id, "skill_level_id": cls.levels[80].id}),
            (0, 0, {"skill_type_id": stype.id, "skill_id": cls.skill_b.id, "skill_level_id": cls.levels[60].id}),
        ]

    def _give_skills(self, employee, a=80, b=30):
        employee.employee_skill_ids = [
            (0, 0, {"skill_type_id": self.stype.id, "skill_id": self.skill_a.id, "skill_level_id": self.levels[a].id}),
            (0, 0, {"skill_type_id": self.stype.id, "skill_id": self.skill_b.id, "skill_level_id": self.levels[b].id}),
        ]

    def _request(self, user=None, **kw):
        vals = {"employee_id": self.employee.id, "kind": "transfer", "target_department_id": self.dept_b.id}
        vals.update(kw)
        return self.env["his.hr.mobility.request"].with_user(user or self.employee_user).create(vals)

    def _study(self, **kw):
        req = self._request(**kw)
        req.action_submit()
        return req

    def _proposal(self, **kw):
        req = self._study(**kw)
        req.with_user(self.talent_user).action_ask_opinions()
        for op in req.sudo().opinion_ids:
            op.with_user(op.user_id).action_give("favourable", "Good fit.")
        return req

    def _director(self, wage=85000, **kw):
        req = self._proposal(**kw)
        req.with_user(self.talent_user).action_propose(EFFECTIVE, wage, 3)
        return req

    def _approved(self, **kw):
        req = self._director(**kw)
        req.with_user(self.director_user).action_approve()
        return req

    def _signed(self, **kw):
        req = self._approved(**kw)
        ack = req.sudo().ack_id
        self.assertTrue(ack._his_sign(ack.signer_name, "127.0.0.1"))
        return req

    def _acts(self, record, user):
        return record.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def _cron(self, today):
        self.env["his.hr.mobility.request"]._cron_his_mobility(today=today)
