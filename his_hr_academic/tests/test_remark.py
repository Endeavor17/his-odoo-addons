from odoo.exceptions import AccessError, ValidationError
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
        # the author is set by Odoo, never chosen (review 7.1 I1: not even through a default)
        Remark = self.env["his.acad.remark"].with_user(self.users["hr"])
        forced = Remark.create({"person_id": self.person.id, "body": "x", "author_id": self.users["quality"].id})
        defaulted = Remark.with_context(default_author_id=self.users["quality"].id).create(
            {"person_id": self.person.id, "body": "y"}
        )
        self.assertEqual((forced.author_id, defaulted.author_id), (self.users["hr"], self.users["hr"]))

    def test_quality_picks_a_teacher(self):
        # review 7.1 I2: QA have no read on persons; the picker answers names only
        found = (
            self.env["his.person"]
            .with_user(self.users["quality"])
            .with_context(his_acad_pick_teacher=1)
            .web_name_search("Remarque", {})
        )
        self.assertEqual([r["id"] for r in found], [self.person.id])

    def test_remark_read_by_role(self):
        remark = self._remark()
        self.env.invalidate_all()
        self.assertEqual(remark.with_user(self.users["pedagogy"]).body, "Retards repetes en novembre.")
        portal = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Acad portal",
                    "login": "acad.portal.remark@his.test",
                    "group_ids": [(6, 0, self.env.ref("base.group_portal").ids)],
                }
            )
        )
        for user in (self.users["finance"], self.users["director"], self.it, self.plain, portal):
            self.env.invalidate_all()
            with self.assertRaises(AccessError, msg=user.login):
                remark.with_user(user).read(["body"])

    def test_remark_only_on_a_teacher(self):
        student = self.env["his.person"].sudo().create({"name": "Etudiant", "type_personne": "etudiant"})
        with self.assertRaises(ValidationError):
            self.env["his.acad.remark"].with_user(self.users["quality"]).create({"person_id": student.id, "body": "x"})

    def test_remark_reopened_and_searched_by_its_writers(self):
        # final review I1: the form reads display_name, the search bar searches the teacher
        remark = self._remark()
        for key in ("quality", "hr", "pedagogy"):
            self.env.invalidate_all()
            Remark = self.env["his.acad.remark"].with_user(self.users[key])
            self.assertTrue(Remark.browse(remark.id).web_read({"display_name": {}})[0]["display_name"], key)
            self.assertIn(remark, Remark.search([("teacher_name", "ilike", "Remarque")]), key)
