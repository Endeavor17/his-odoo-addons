from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin
from .test_renewal import RenewalMixin, profile


@tagged("post_install", "-at_install")
class TestRenewalEnd(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase):
    """11.1 + drawio 04 delta 6 (R7-9): IT disables the badge, Faculty Affairs collect and archive."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls.it = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "IT fin",
                    "login": "acad.it.end@his.test",
                    "group_ids": [(6, 0, [cls.env.ref("his_hr_dossier.group_hr_it").id])],
                }
            )
        )
        cls.env.company.his_hr_it_user_id = cls.it
        cls.teacher = cls._signed_teacher("Fin Enseignant", "fin@example.dz")
        cls.employee = cls.teacher.employee_id
        cls.employee.sudo().his_badge_state = "handed"
        cls.semester.sudo().with_context(his_acad_today=date(2027, 6, 1)).action_his_open_renewal()
        cls.renewal = cls.env["his.acad.renewal"].sudo().search([("person_id", "=", cls.teacher.person_id.id)])

    def _end(self):
        self.renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=date(2027, 6, 1))
        self.renewal.with_user(self.users["pedagogy"]).action_his_end(reason="Fin de collaboration")

    def _fa(self):
        return self.renewal.with_user(self.users["hr"])

    def test_end_gives_it_a_todo(self):
        self._end()
        todo = self.employee.sudo().activity_ids.filtered(lambda a: a.user_id == self.it)
        self.assertEqual(len(todo), 1)
        self.assertIn("Fin Enseignant", todo.summary)

    def test_only_it_disables_the_badge(self):
        self._end()
        public = self.env["hr.employee.public"].browse(self.employee.id)
        for user in (self.users["hr"], self.users["pedagogy"], self.plain):
            with self.assertRaises(AccessError, msg=user.login):
                public.with_user(user).action_his_badge_disable()
        public.with_user(self.it).action_his_badge_disable()
        self.assertEqual(self.employee.sudo().his_badge_state, "disabled")
        self.assertFalse(self.employee.sudo().activity_ids.filtered(lambda a: a.user_id == self.it), "to-do done")

    def test_collect_then_archive_with_box(self):
        self._end()
        with self.assertRaises(UserError):
            self._fa().action_his_archive()  # not collected yet
        self._fa().action_his_collect()
        self.assertEqual(self.renewal.state, "collected")
        self.env["hr.employee.public"].browse(self.employee.id).with_user(self.it).action_his_badge_disable()
        with self.assertRaises(UserError):
            self._fa().action_his_archive()  # no box
        self._fa().write({"archive_box": "Boite 12"})
        self._fa().action_his_archive()
        self.assertEqual(self.renewal.state, "archived")
        self.assertIn("Boite 12", self.renewal.his_step_ids.mapped("reason"))
        with self.assertRaises(AccessError):
            self.renewal.with_user(self.users["pedagogy"]).action_his_collect()

    def test_archive_waits_for_badge(self):
        self._end()
        self._fa().action_his_collect()
        self._fa().write({"archive_box": "Boite 3"})
        with self.assertRaises(UserError):
            self._fa().action_his_archive()
        self.assertEqual(self.renewal.state, "collected")

    def test_collect_only_after_end(self):
        with self.assertRaises(UserError):
            self._fa().action_his_collect()

    def test_login_and_employee_kept_after_archive(self):
        self._end()
        self._fa().action_his_collect()
        self.env["hr.employee.public"].browse(self.employee.id).with_user(self.it).action_his_badge_disable()
        self._fa().write({"archive_box": "Boite 1"})
        self._fa().action_his_archive()
        user = self.teacher.person_id.partner_id.user_ids
        self.assertTrue(user.active and self.employee.active)

    def test_staff_who_teach_keep_their_badge(self):
        # review 7.5 I1: a staff member whose teaching ends still works at HIS
        person = (
            self.env["his.person"]
            .sudo()
            .create({"name": "Staff Fin", "type_personne": "employe", "email": "staff.fin@example.dz"})
        )
        employee = self.env["hr.employee"].sudo().create({"name": "Staff Fin", "person_id": person.id})
        sheet = (
            self.env["his.acad.sheet"]
            .sudo()
            .create(
                {
                    "person_id": person.id,
                    "semester_id": self.semester.id,
                    "line_ids": [
                        (0, 0, {"module_id": self.mod_a.id, "mode": "classroom", "hours_lecture": 1.5, "weeks": 12})
                    ],
                }
            )
        )
        sheet.state = "accepted"
        self.env["his.acad.contract"].sudo()._his_from_lines(sheet.line_ids).state = "signed"
        self.semester.sudo().with_context(his_acad_today=date(2027, 6, 1)).action_his_open_renewal()
        renewal = self.env["his.acad.renewal"].sudo().search([("person_id", "=", person.id)])
        renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=date(2027, 6, 1))
        renewal.with_user(self.users["pedagogy"]).action_his_end(reason="Plus de cours")
        self.assertFalse(employee.activity_ids.filtered(lambda a: a.user_id == self.it))

    def test_returning_teacher_badge_requested_again(self):
        # review 7.5 I2
        self.employee.sudo().his_badge_state = "disabled"
        self.employee._his_badge_request()
        self.assertEqual(self.employee.sudo().his_badge_state, "requested")

    def test_badge_disable_checks_the_state(self):
        # review 7.5 M1
        self.employee.sudo().his_badge_state = "none"
        with self.assertRaises(UserError):
            self.employee.with_user(self.it).action_his_badge_disable()

    def test_archive_box_locked_once_archived(self):
        # review 7.5 M2
        self._end()
        self._fa().action_his_collect()
        self.env["hr.employee.public"].browse(self.employee.id).with_user(self.it).action_his_badge_disable()
        self._fa().write({"archive_box": "Boite 7"})
        self._fa().action_his_archive()
        with self.assertRaises(UserError):
            self._fa().write({"archive_box": "Boite 8"})

    def test_staff_who_teach_archived_with_their_badge(self):
        # final review I2: their badge stays, archiving does not wait for it
        person = (
            self.env["his.person"]
            .sudo()
            .create({"name": "Staff Archive", "type_personne": "employe", "email": "staff.arch@example.dz"})
        )
        employee = self.env["hr.employee"].sudo().create({"name": "Staff Archive", "person_id": person.id})
        employee.his_badge_state = "handed"
        sheet = (
            self.env["his.acad.sheet"]
            .sudo()
            .create(
                {
                    "person_id": person.id,
                    "semester_id": self.semester.id,
                    "line_ids": [
                        (0, 0, {"module_id": self.mod_a.id, "mode": "classroom", "hours_lecture": 1.5, "weeks": 12})
                    ],
                }
            )
        )
        sheet.state = "accepted"
        self.env["his.acad.contract"].sudo()._his_from_lines(sheet.line_ids).state = "signed"
        self.semester.sudo().with_context(his_acad_today=date(2027, 6, 1)).action_his_open_renewal()
        renewal = self.env["his.acad.renewal"].sudo().search([("person_id", "=", person.id)])
        renewal._his_portal_answer({**profile(self.env), "continue_wish": "no"}, today=date(2027, 6, 1))
        renewal.with_user(self.users["pedagogy"]).action_his_end(reason="Plus de cours")
        fa = renewal.with_user(self.users["hr"])
        fa.action_his_collect()
        fa.write({"archive_box": "Boite S"})
        fa.action_his_archive()
        self.assertEqual((renewal.state, employee.his_badge_state), ("archived", "handed"))

    def test_renewals_searched_by_teacher(self):
        for key in ("hr", "pedagogy"):
            self.env.invalidate_all()
            found = (
                self.env["his.acad.renewal"].with_user(self.users[key]).search([("teacher_name", "ilike", "Fin Ens")])
            )
            self.assertEqual(found, self.renewal, key)
