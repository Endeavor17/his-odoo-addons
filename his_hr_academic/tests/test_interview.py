from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, tagged

from .common import HisAcadCase
from .test_need import NeedMixin

SCORES = ("style", "behaviour", "class", "expertise")


class InterviewMixin(NeedMixin):
    def _ready(self, email="i1@example.dz", validate=True, hours=48):
        need = self._need()
        need.action_submit()
        app = self._pool_applicant(email, modules=self.mod_a)
        self._shortlist(need, app)
        need.with_user(self.users["hr"]).action_propose()
        if validate:
            need.action_validate()
        slot = (
            self.env["his.hr.interview.slot"]
            .with_user(self.users["hr"])
            .create(
                {
                    "job_id": self.job.id,
                    "start": fields.Datetime.now() + timedelta(hours=hours),
                    "interviewer_ids": [(6, 0, self.users["hr"].ids)],
                }
            )
        )
        return need, app, slot

    def _book(self, app, slot, user=None):
        wizard = (
            self.env["his.acad.book.wizard"]
            .with_user(user or self.users["hr"])
            .create({"applicant_id": app.id, "slot_id": slot.id})
        )
        return wizard.action_book()

    def _fill_grid(self, app, scores=(8, 7, 9, 6)):
        answer = app.sudo().his_acad_grid_input_id
        for key, value in zip(SCORES, scores, strict=True):
            question = self.env.ref(f"his_hr_academic.survey_acad_interview_q_{key}")
            self.env["survey.user_input.line"].sudo().create(
                {
                    "user_input_id": answer.id,
                    "question_id": question.id,
                    "answer_type": "numerical_box",
                    "value_numerical_box": value,
                }
            )
        answer.sudo().state = "done"

    def _mails(self, email):
        return self.env["mail.mail"].sudo().search([("email_to", "ilike", email)])

    def _validated(self, email="v1@example.dz", modules=None, need_modules=None):
        need = self._need(modules=need_modules)
        need.action_submit()
        app = self._pool_applicant(email, modules=modules or self.mod_a)
        self._shortlist(need, app)
        need.with_user(self.users["hr"]).action_propose()
        need.action_validate()
        slot = (
            self.env["his.hr.interview.slot"]
            .with_user(self.users["hr"])
            .create(
                {
                    "job_id": self.job.id,
                    # une minute de plus par creneau : (poste, debut) est unique
                    "start": fields.Datetime.now()
                    + timedelta(days=5, minutes=self.env["his.hr.interview.slot"].sudo().search_count([]) + 1),
                    "interviewer_ids": [(6, 0, self.users["hr"].ids)],
                }
            )
        )
        self._book(app, slot)
        self._fill_grid(app)
        app.with_user(self.users["pedagogy"]).action_his_acad_validate()
        return need, app


@tagged("post_install", "-at_install")
class TestInterview(InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._need_setup()

    def test_booking_schedules_interview(self):
        need, app, slot = self._ready()
        self._book(app, slot)
        self.assertEqual(app.his_acad_state, "interview_scheduled")
        self.assertEqual(slot.sudo().state, "booked")
        attendees = slot.sudo().calendar_event_id.partner_ids
        self.assertIn(self.users["hr"].partner_id, attendees)
        self.assertIn(need.requester_id.partner_id, attendees)
        grid = app.sudo().his_acad_grid_input_id
        self.assertEqual(grid.survey_id, self.env.ref("his_hr_academic.survey_acad_interview"))
        self.assertEqual(grid.partner_id, self.users["hr"].partner_id)
        self.assertTrue(self._mails("i1@example.dz"))
        todo = app.sudo().activity_ids.filtered(lambda a: a.user_id == need.requester_id)
        self.assertTrue(todo)
        self.assertIn("Interview scheduled", app.sudo().his_step_ids.mapped("step"))

    def test_same_slot_twice_refused(self):
        _need, app, slot = self._ready()
        _need2, other, _slot2 = self._ready(email="i2@example.dz", hours=72)
        self._book(app, slot)
        with self.assertRaises(UserError):
            self._book(other, slot)
        self.assertEqual(other.his_acad_state, "shortlisted")

    def test_booking_needs_validated_list(self):
        _need, app, slot = self._ready(validate=False)
        with self.assertRaises(UserError):
            self._book(app, slot)

    def test_only_faculty_affairs_books(self):
        _need, app, slot = self._ready()
        with self.assertRaises(AccessError):
            self._book(app, slot, user=self.users["pedagogy"])

    def test_decision_needs_finished_grid(self):
        _need, app, slot = self._ready()
        self._book(app, slot)
        with self.assertRaises(UserError):
            app.with_user(self.users["pedagogy"]).action_his_acad_validate()

    def test_programme_head_validates_and_score_is_the_sum(self):
        _need, app, slot = self._ready()
        self._book(app, slot)
        self._fill_grid(app)
        app.with_user(self.users["pedagogy"]).action_his_acad_validate()
        self.assertEqual(app.his_acad_state, "validated")
        self.assertEqual(app.his_acad_score, 30)
        line = app.sudo().his_step_ids.filtered(lambda s: s.step == "Interview decision")
        self.assertEqual(line.decision, "approved")

    def test_reject_needs_reason_and_mails(self):
        _need, app, slot = self._ready()
        self._book(app, slot)
        self._fill_grid(app, scores=(3, 4, 2, 5))
        with self.assertRaises(UserError):
            app.with_user(self.users["pedagogy"]).action_his_acad_reject(reason="")
        self._reason(app, "action_his_acad_reject", "Micro-teaching too weak for L1", self.users["pedagogy"])
        self.assertEqual(app.his_acad_state, "not_validated")
        self.assertEqual(app.his_acad_score, 14)
        refusal = self._mails("i1@example.dz").filtered(lambda m: "Micro-teaching too weak" in (m.body_html or ""))
        self.assertTrue(refusal)

    def test_decision_needs_every_score(self):
        _need, app, slot = self._ready()
        self._book(app, slot)
        self._fill_grid(app)
        app.sudo().his_acad_grid_input_id.user_input_line_ids[:1].unlink()
        with self.assertRaises(UserError):
            app.with_user(self.users["pedagogy"]).action_his_acad_validate()
        self.assertEqual(self.env.ref("his_hr_academic.survey_acad_interview").questions_layout, "one_page")

    def test_faculty_affairs_reads_academic_grids_only(self):
        _need, app, slot = self._ready()
        self._book(app, slot)
        other = self.env["survey.survey"].sudo().create({"title": "Staff evaluation"})
        staff_answer = other._create_answer(user=self.env.user, check_attempts=False)
        Inputs = self.env["survey.user_input"].with_user(self.users["hr"])
        self.assertFalse(Inputs.search([("id", "=", staff_answer.id)]))
        self.assertEqual(Inputs.search([("id", "=", app.sudo().his_acad_grid_input_id.id)]).applicant_id, app)

    def test_others_cannot_decide(self):
        _need, app, slot = self._ready()
        self._book(app, slot)
        self._fill_grid(app)
        for key in ("director", "quality", "campus"):
            with self.assertRaises(AccessError):
                app.with_user(self.users[key]).action_his_acad_validate()

    def test_no_show_goes_back_to_shortlisted(self):
        _need, app, slot = self._ready()
        self._book(app, slot)
        grid = app.sudo().his_acad_grid_input_id
        slot.with_user(self.users["hr"]).action_no_show()
        self.assertEqual(app.his_acad_state, "shortlisted")
        self.assertFalse(grid.exists())
        self.assertIn("No-show", app.sudo().his_step_ids.mapped("step"))

    def test_reminder_day_before_reaches_academic_interview(self):
        _need, app, slot = self._ready(hours=10)
        self._book(app, slot)
        before = len(self._mails("i1@example.dz"))
        self.env["his.hr.interview.slot"]._cron_interview_reminders()
        self.assertTrue(slot.sudo().reminded)
        self.assertEqual(len(self._mails("i1@example.dz")), before + 1)


@tagged("post_install", "-at_install")
class TestInterviewGridPage(InterviewMixin, HisAcadCase, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._need_setup()
        cls.users["pedagogy"].sudo().password = "acad-pedagogy-pw"  # noqa: S105

    def test_programme_head_opens_the_common_grid(self):
        _need, app, slot = self._ready()
        self._book(app, slot)
        action = app.with_user(self.users["pedagogy"]).action_his_acad_open_grid()
        self.authenticate("acad.pedagogy@his.test", "acad-pedagogy-pw")
        page = self.url_open(action["url"])
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("Survey Access Error", page.text)
        self.assertIn("Teacher Interview Grid", page.text)
