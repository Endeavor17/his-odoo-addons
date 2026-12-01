"""Le monde des tests conges : celui des tests d'embauche (vague 1), plus un
poste pour la responsable et la salariee, et un compte pour la salariee."""

from odoo.addons.his_hr_lifecycle.tests.common import HisHiringCase


class HisLeaveCase(HisHiringCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.staff_job = cls.env["hr.job"].create({"name": "Officer (leave test)"})
        cls.employee_user = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Sara Salariee",
                    "login": "sara@his.test",
                    "email": "sara@his.test",
                    "group_ids": [(6, 0, cls.env.ref("base.group_user").ids)],
                }
            )
        )
        cls.employee.write({"user_id": cls.employee_user.id, "job_id": cls.staff_job.id})
        cls.manager_emp.job_id = cls.staff_job
        cls.employee.leave_manager_id = cls.manager_user
