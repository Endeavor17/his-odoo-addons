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
        for key in ("hr", "pedagogy", "director", "quality", "campus"):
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
