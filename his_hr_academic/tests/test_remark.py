from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisAcadCase


@tagged("post_install", "-at_install")
class TestRemark(HisAcadCase):
    """9.1 (R7-7): QA and Faculty Affairs write remarks, nobody edits them, programme heads read."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.person = cls.env["his.person"].sudo().create({"name": "Enseignant Remarque", "type_personne": "enseignant"})
        cls.it = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Acad IT",
                    "login": "acad.it@his.test",
                    "group_ids": [(6, 0, [cls.env.ref("his_hr_dossier.group_hr_it").id])],
                }
            )
        )

    def _remark(self, key="quality", body="Retards repetes en novembre."):
        return (
            self.env["his.acad.remark"].with_user(self.users[key]).create({"person_id": self.person.id, "body": body})
        )

    def test_quality_and_faculty_affairs_write_a_remark(self):
        remark = self._remark()
        self.assertEqual(remark.author_id, self.users["quality"])
        self.assertTrue(remark.date)
        self.assertEqual(self._remark("hr").author_id, self.users["hr"])
        with self.assertRaises(AccessError):
            self._remark("pedagogy")

    def test_remark_never_changes(self):
        remark = self._remark()
        with self.assertRaises(AccessError):
            remark.with_user(self.users["quality"]).write({"body": "autre"})
        with self.assertRaises(AccessError):
            remark.with_user(self.users["hr"]).unlink()
        with self.assertRaises(AccessError):
            # the author is set by Odoo, never chosen
            self.env["his.acad.remark"].with_user(self.users["hr"]).create(
                {"person_id": self.person.id, "body": "x", "author_id": self.users["quality"].id}
            )

    def test_remark_read_by_role(self):
        remark = self._remark()
        self.env.invalidate_all()
        self.assertEqual(remark.with_user(self.users["pedagogy"]).body, "Retards repetes en novembre.")
        for user in (self.users["finance"], self.users["director"], self.it, self.plain):
            self.env.invalidate_all()
            with self.assertRaises(AccessError, msg=user.login):
                remark.with_user(user).read(["body"])

    def test_remark_only_on_a_teacher(self):
        student = self.env["his.person"].sudo().create({"name": "Etudiant", "type_personne": "etudiant"})
        with self.assertRaises(Exception):
            self.env["his.acad.remark"].with_user(self.users["quality"]).create({"person_id": student.id, "body": "x"})
