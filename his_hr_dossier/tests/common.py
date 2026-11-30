"""Le petit monde commun aux tests RH : un titulaire par role RH, une
responsable d'equipe, une salariee (sans compte) et un enseignant (sans compte),
tous deux sous la responsable, avec un contrat CDD."""

from odoo.tests import TransactionCase


class HisHrCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        Users = cls.env["res.users"].with_context(no_reset_password=True)

        def user(name, login, *groups):
            return Users.create(
                {
                    "name": name,
                    "login": login,
                    "email": login,
                    "group_ids": [(6, 0, [ref(g).id for g in ("base.group_user", *groups)])],
                }
            )

        cls.head_user = user("Hanane Head", "head.hr@his.test", "his_hr_dossier.group_hr_head")
        cls.admin_user = user("Amel Admin", "admin.hr@his.test", "his_hr_dossier.group_hr_admin")
        cls.it_user = user("Ilyes IT", "it.hr@his.test", "his_hr_dossier.group_hr_it")
        cls.payroll_user = user("Pierre Paie", "payroll.hr@his.test", "his_hr_dossier.group_hr_payroll")
        cls.manager_user = user("Mounia Manager", "manager.hr@his.test", "his_hr_dossier.group_hr_team_manager")
        cls.training_user = user("Farah Formation", "training.hr@his.test", "his_hr_dossier.group_hr_training")
        cls.attendance_user = user("Paul Pointage", "attendance.hr@his.test", "his_hr_dossier.group_hr_attendance")
        cls.talent_user = user("Tarik Talent", "talent.hr@his.test", "his_hr_dossier.group_hr_talent")
        cls.director_user = user("Driss Directeur", "director.hr@his.test", "his_hr_dossier.group_hr_director")

        Employee = cls.env["hr.employee"]
        for u in (
            cls.head_user,
            cls.admin_user,
            cls.it_user,
            cls.payroll_user,
            cls.training_user,
            cls.attendance_user,
        ):
            Employee.create({"name": u.name, "user_id": u.id})
        cls.manager_emp = Employee.create({"name": cls.manager_user.name, "user_id": cls.manager_user.id})
        cdd = ref("his_hr_base.contract_type_dz_cdd")
        cls.employee = Employee.create(
            {
                "name": "Sara Salariee",
                "parent_id": cls.manager_emp.id,
                "private_email": "sara@perso.test",
                "contract_type_id": cdd.id,
                "contract_date_start": "2026-01-01",
            }
        )
        cls.teacher = Employee.create(
            {
                "name": "Tarek Enseignant",
                "parent_id": cls.manager_emp.id,
                "private_email": "tarek@perso.test",
                "contract_type_id": cdd.id,
                "contract_date_start": "2026-01-01",
            }
        )
        cls.teacher.person_id.sudo().type_personne = "enseignant"

        cls.env.company.write(
            {
                "his_hr_admin_user_id": cls.admin_user.id,
                "his_hr_head_user_id": cls.head_user.id,
                "his_hr_it_user_id": cls.it_user.id,
                "his_hr_payroll_user_id": cls.payroll_user.id,
                "his_hr_training_user_id": cls.training_user.id,
                "his_hr_attendance_user_id": cls.attendance_user.id,
            }
        )
