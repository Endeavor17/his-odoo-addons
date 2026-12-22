from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisAcadCase


@tagged("post_install", "-at_install")
class TestAccess(HisAcadCase):
    def _sees_root(self, user):
        root = self.env.ref("his_hr_academic.menu_acad_root")
        self.env.invalidate_all()
        return root.id in self.env["ir.ui.menu"].with_user(user)._visible_menu_ids()

    def test_plain_employee_sees_no_academic_menu(self):
        self.assertFalse(self._sees_root(self.plain))
        self.assertFalse(self._sees_root(self.users["integration"]), "the service account has no screen")

    def test_business_groups_see_the_menu(self):
        for key in ("hr", "pedagogy", "director", "quality", "campus", "validator", "pfe"):
            self.assertTrue(self._sees_root(self.users[key]), key)

    def test_role_on_post_grants_group(self):
        job = self.env["hr.job"].create(
            {"name": "Registrar (test)", "role_ids": [(6, 0, self.env.ref("his_hr_academic.role_acad_pedagogy").ids)]}
        )
        user = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Registrar",
                    "login": "acad.registrar@his.test",
                    "group_ids": [(6, 0, self.env.ref("base.group_user").ids)],
                }
            )
        )
        self.env["hr.employee"].create({"name": "Registrar", "user_id": user.id, "job_id": job.id})
        self.assertTrue(user.has_group("his_hr_academic.group_acad_pedagogy"))
        self.assertFalse(user.has_group("his_hr_academic.group_acad_hr"))

    def test_catalogue_written_by_hr_and_pedagogy_only(self):
        faculty = self.env["his.faculty"].search([], limit=1) or self.env["his.faculty"].create(
            {"code": "MI", "name": "MI"}
        )
        for key in ("hr", "pedagogy"):
            module = (
                self.env["his.academic.module"]
                .with_user(self.users[key])
                .create({"code": f"TACL{key}", "name": "Module", "faculty_id": faculty.id})
            )
            module.name = "Renamed"
        for key in ("director", "quality", "campus", "integration"):
            with self.assertRaises(AccessError, msg=key):
                self.env["his.academic.module"].with_user(self.users[key]).create(
                    {"code": f"TACL{key}", "name": "Module", "faculty_id": faculty.id}
                )

    def test_each_role_grants_its_own_group(self):
        pairs = {
            "role_acad_faculty_affairs": "group_acad_hr",
            "role_acad_pedagogy": "group_acad_pedagogy",
            "role_acad_director": "group_acad_director",
            "role_acad_quality": "group_acad_quality",
            "role_acad_campus": "group_acad_campus",
            "role_acad_validator": "group_acad_validator",
            "role_acad_pfe": "group_acad_pfe",
            "role_n8n_academic": "group_acad_integration",
        }
        for role, group in pairs.items():
            self.assertEqual(
                self.env.ref(f"his_hr_academic.{role}").group_ids, self.env.ref(f"his_hr_academic.{group}"), role
            )
        self.assertEqual(self.env.ref("his_hr_academic.role_n8n_academic").kind, "service")
        self.assertEqual(
            self.env.ref("his_hr_academic.res_groups_privilege_acad").category_id,
            self.env.ref("his_access_base.module_category_his_access"),
        )

    def test_service_account_has_only_integration_group(self):
        svc = self.env.ref("his_hr_academic.user_svc_n8n_academic")
        self.assertEqual(svc.login, "svc_n8n_academic")
        self.assertEqual(svc.his_account_type, "service")
        self.assertFalse(svc.share)
        self.assertTrue(svc.has_group("his_hr_academic.group_acad_integration"))
        self.assertEqual(
            svc.group_ids, self.env.ref("base.group_user") | self.env.ref("his_hr_academic.group_acad_integration")
        )
        self.assertFalse(svc.employee_ids)
        self.assertFalse(svc.sudo().his_access_issue)
        for key in ("hr", "pedagogy", "director", "quality", "campus"):
            self.assertFalse(svc.has_group(f"his_hr_academic.group_acad_{key}"), key)
        for group in ("hr.group_hr_user", "base.group_erp_manager", "base.group_system"):
            self.assertFalse(svc.has_group(group), group)
        self.env.cr.execute("SELECT password FROM res_users WHERE id = %s", [svc.id])
        self.assertFalse(self.env.cr.fetchone()[0], "no password: the key is minted by hand on each database")
        self.assertFalse(self.env["res.users.apikeys"].sudo().search([("user_id", "=", svc.id)]))
