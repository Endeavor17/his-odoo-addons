from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin
from .test_renewal import RenewalMixin, profile, wishes


@tagged("post_install", "-at_install")
class TestRenewalDecision(RenewalMixin, ContractMixin, InterviewMixin, HisAcadCase):
    """10.2/11.1 (R7-6, R7-8): the programme head decides, assigns modules; the assignment table."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._renewal_setup()
        cls.teacher = cls._signed_teacher("Decide Enseignant", "decide@example.dz")
        cls.semester.sudo().with_context(his_acad_today=date(2027, 6, 1)).action_his_open_renewal()
        cls.renewal = cls.env["his.acad.renewal"].sudo().search([("person_id", "=", cls.teacher.person_id.id)])
        cls.group_next = cls.env["his.academic.group"].create(
            {"name": "L1-MI-G1-FR", "semester_id": cls.next_semester.id, "faculty_id": cls.mi.id}
        )
        Course = cls.env["his.academic.course"]
        cls.course_a = Course.create(
            {
                "semester_id": cls.next_semester.id,
                "group_id": cls.group_next.id,
                "module_id": cls.mod_a.id,
                "mode": "classroom",
                "hours_lecture": 3,
                "hours_total": 42,
            }
        )
        cls.course_eco = Course.create(
            {
                "semester_id": cls.next_semester.id,
                "group_id": cls.group_next.id,
                "module_id": cls.mod_eco.id,
                "mode": "classroom",
            }
        )

    def _answer(self, wish="yes"):
        values = {**profile(self.env), "continue_wish": wish}
        if wish == "yes":
            values.update(wishes=wishes(self.mod_a, self.mod_b), weekly_hours=6)
        self.assertEqual(self.renewal._his_portal_answer(values, today=date(2027, 6, 1)), [])

    def _head(self):
        return self.renewal.with_user(self.users["pedagogy"])

    def _decision_mails(self):
        return (
            self.env["mail.mail"]
            .sudo()
            .search([("email_to", "ilike", "decide@example.dz"), ("model", "=", "his.acad.renewal")])
        )

    def test_decision_by_programme_head_only(self):
        self._answer()
        for key in ("hr", "quality", "director"):
            with self.assertRaises(AccessError, msg=key):
                self.renewal.with_user(self.users[key]).action_his_continue()
        self._head().action_his_continue()
        self.assertEqual(self.renewal.state, "continue")
        step = self.renewal.his_step_ids.filtered(lambda s: s.step == "Continuation decided")
        self.assertEqual(step.decision, "approved")

    def test_end_needs_a_reason(self):
        self._answer("no")
        with self.assertRaises(UserError):
            self._head().action_his_end(reason="")
        self._head().action_his_end(reason="Ne souhaite pas continuer")
        self.assertEqual(self.renewal.state, "ended")
        self.assertIn("Ne souhaite pas continuer", self.renewal.his_step_ids.mapped("reason"))

    def test_decide_without_answer_only_after_deadline(self):
        with self.assertRaises(UserError):
            self._head().with_context(his_acad_today=date(2027, 6, 20)).action_his_continue()
        self._head().with_context(his_acad_today=date(2027, 6, 21)).action_his_end(reason="Pas de reponse")
        self.assertEqual(self.renewal.state, "ended")

    def test_decision_mails(self):
        self._answer()  # mailed too: the count starts after it
        before = len(self._decision_mails())
        self._head().action_his_continue_conditional(reason="Assiduite a ameliorer")
        self.assertEqual(self.renewal.condition, "Assiduite a ameliorer")
        mail = self._decision_mails()[:1]
        self.assertEqual(len(self._decision_mails()), before + 1)
        self.assertIn("Assiduite a ameliorer", mail.body_html)

    def test_condition_through_the_reason_dialog(self):
        self._answer()
        wizard = (
            self.env["his.acad.reason.wizard"]
            .with_user(self.users["pedagogy"])
            .create(
                {
                    "res_model": "his.acad.renewal",
                    "res_ids": self.renewal.ids,
                    "method": "action_his_continue_conditional",
                    "reason": "Sous condition",
                }
            )
        )
        wizard.action_confirm()
        self.assertEqual((self.renewal.state, self.renewal.condition), ("continue", "Sous condition"))

    def test_assign_creates_draft_renewal_sheet(self):
        self._answer()
        self._head().action_his_continue()
        self._head().action_his_assign(self.mod_a | self.mod_b)
        sheet = self.renewal.sheet_id
        self.assertEqual((self.renewal.state, sheet.state, sheet.source), ("assigned", "draft", "renewal"))
        self.assertEqual((sheet.semester_id, sheet.person_id), (self.next_semester, self.teacher.person_id))
        line_a = sheet.line_ids.filtered(lambda line: line.module_id == self.mod_a)
        self.assertEqual((line_a.group_id, line_a.mode, line_a.hours_lecture), (self.group_next, "classroom", 3))
        self.assertEqual(sheet.line_ids.module_id, self.mod_a | self.mod_b)
        with self.assertRaises(UserError):
            self._head().action_his_assign(self.mod_a)

    def test_assign_only_after_continue(self):
        self._answer()
        with self.assertRaises(UserError):
            self._head().action_his_assign(self.mod_a)

    def test_renewal_sheet_send_mails_the_teacher(self):
        self._answer()
        self._head().action_his_continue()
        self._head().action_his_assign(self.mod_a)
        self._send_offer(self.renewal.sheet_id)
        mail = (
            self.env["mail.mail"]
            .sudo()
            .search([("email_to", "ilike", "decide@example.dz"), ("attachment_ids.name", "=like", "HR-03_%")])
        )
        self.assertEqual(len(mail), 1)

    def test_course_covered_by_sheet_line(self):
        self.assertFalse(self.course_a.his_acad_covered)
        self._answer()
        self._head().action_his_continue()
        self._head().action_his_assign(self.mod_a)
        self.course_a.invalidate_recordset()
        self.assertTrue(self.course_a.his_acad_covered)
        self.assertFalse(self.course_eco.his_acad_covered)
        Course = self.env["his.academic.course"]
        self.assertEqual(
            Course.search([("his_acad_covered", "=", False), ("semester_id", "=", self.next_semester.id)]),
            self.course_eco,
        )

    def test_uncovered_make_one_draft_need_per_department(self):
        self.mod_b_course = self.env["his.academic.course"].create(
            {
                "semester_id": self.next_semester.id,
                "group_id": self.group_next.id,
                "module_id": self.mod_b.id,
                "mode": "live",
            }
        )
        self.next_semester.with_user(self.users["pedagogy"]).action_his_create_uncovered_needs()
        needs = self.env["his.acad.need"].sudo().search([("semester_id", "=", self.next_semester.id)])
        self.assertEqual(len(needs), 2)
        self.assertEqual(set(needs.mapped("state")), {"draft"})
        self.assertEqual(needs.filtered(lambda n: n.faculty_id == self.mi).module_ids, self.mod_a | self.mod_b)
        self.assertEqual(needs.requester_id, self.users["pedagogy"])
        with self.assertRaises(AccessError):
            self.next_semester.with_user(self.users["quality"]).action_his_create_uncovered_needs()

    def test_semester_ready_when_nothing_uncovered(self):
        self.assertFalse(self.next_semester.his_acad_assignments_ready)
        self.course_eco.active = False
        self._answer()
        self._head().action_his_continue()
        self._head().action_his_assign(self.mod_a)
        self.env.invalidate_all()  # a computed, not stored, value: each screen reads it afresh
        self.assertTrue(self.next_semester.his_acad_assignments_ready)

    def test_every_decision_logs_a_step(self):
        self._answer()
        self._head().action_his_continue()
        self._head().action_his_assign(self.mod_a)
        steps = self.renewal.his_step_ids.mapped("step")
        for step in ("Renewal survey sent", "Survey answered", "Continuation decided", "Modules assigned"):
            self.assertIn(step, steps)

    def test_line_without_group_covers_one_course_only(self):
        # review 7.4 I1: a module offered to two groups, a sheet line without group
        group_2 = self.env["his.academic.group"].create(
            {"name": "L1-MI-G2-FR", "semester_id": self.next_semester.id, "faculty_id": self.mi.id}
        )
        course_2 = self.env["his.academic.course"].create(
            {
                "semester_id": self.next_semester.id,
                "group_id": group_2.id,
                "module_id": self.mod_a.id,
                "mode": "classroom",
            }
        )
        self._answer()
        self._head().action_his_continue()
        self._head().action_his_assign(self.mod_a)
        self.assertFalse(self.renewal.sheet_id.line_ids.group_id, "two courses: the head picks the group")
        self.env.invalidate_all()
        self.assertEqual((self.course_a | course_2).filtered("his_acad_covered"), self.env["his.academic.course"])
        self.renewal.sheet_id.line_ids.group_id = group_2
        self.env.invalidate_all()
        self.assertEqual((self.course_a | course_2).filtered("his_acad_covered"), course_2)
        Course = self.env["his.academic.course"]
        self.assertIn(self.course_a, Course.search([("his_acad_covered", "in", [False])]))

    def test_needs_for_unassigned_twice_make_no_duplicate(self):
        # review 7.4 I3
        Semester = self.next_semester.with_user(self.users["pedagogy"])
        Semester.action_his_create_uncovered_needs()
        count = self.env["his.acad.need"].sudo().search_count([("semester_id", "=", self.next_semester.id)])
        with self.assertRaises(UserError):
            Semester.action_his_create_uncovered_needs()
        self.assertEqual(
            self.env["his.acad.need"].sudo().search_count([("semester_id", "=", self.next_semester.id)]), count
        )

    def test_today_hook_ignores_text(self):
        # review 7.4 minor: an RPC context cannot move the deadline
        self.assertNotEqual(self.renewal.with_context(his_acad_today="2099-01-01")._his_today(), "2099-01-01")

    def test_closed_need_does_not_hide_an_uncovered_group(self):
        # final review I3: needs carry modules, not groups; only open needs count
        need = (
            self.env["his.acad.need"]
            .with_user(self.users["pedagogy"])
            .create(
                {"semester_id": self.next_semester.id, "faculty_id": self.mi.id, "module_ids": [(6, 0, self.mod_a.ids)]}
            )
        )
        need.sudo().state = "covered"
        self.next_semester.with_user(self.users["pedagogy"]).action_his_create_uncovered_needs()
        new = (
            self.env["his.acad.need"]
            .sudo()
            .search([("semester_id", "=", self.next_semester.id), ("state", "=", "draft")])
        )
        self.assertIn(self.mod_a, new.module_ids)

    def test_wishes_of_a_renewal_change_only_through_the_portal(self):
        # final review I4
        self._answer()
        Wish = self.env["his.acad.wish"].with_user(self.users["hr"])
        with self.assertRaises(AccessError):
            Wish.create({"renewal_id": self.renewal.id, "module_id": self.mod_eco.id})
        wish = self.renewal.wish_ids[:1].with_user(self.users["hr"])
        with self.assertRaises(AccessError):
            wish.write({"module_id": self.mod_eco.id})
        with self.assertRaises(AccessError):
            wish.unlink()
