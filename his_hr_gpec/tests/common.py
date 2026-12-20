"""Le monde des tests GPEC : celui de l'evaluation annuelle (fige au 9 mars 2027)
plus un poste tenu par Sara, avec une competence exigee."""

from odoo.addons.his_hr_evaluation.tests.common import HisEvaluationCase


class HisGpecCase(HisEvaluationCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.job_g = cls.env["hr.job"].create({"name": "Analyst (gpec test)", "department_id": cls.dept_a.id})
        cls.job_g.job_skill_ids = [
            (0, 0, {"skill_type_id": cls.stype.id, "skill_id": cls.skill_a.id, "skill_level_id": cls.levels[80].id})
        ]
        cls.employee.job_id = cls.job_g
        cls.Sheet = cls.env["his.hr.job.sheet"]

    def _first_sheet(self, **kw):
        vals = {"job_id": self.job_g.id, "missions": "<p>Count things</p>", "autonomy": "own_tasks"}
        vals.update(kw)
        return self.Sheet.with_user(self.talent_user).create(vals)
