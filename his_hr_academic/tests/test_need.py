from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase


class NeedMixin:
    @classmethod
    def _need_setup(cls):
        env = cls.env
        cls.job = env["hr.job"].create({"name": "Teacher (need test)", "his_academic": True})
        Faculty = env["his.faculty"].with_context(active_test=False)
        cls.mi = Faculty.search([("code", "=", "MI")], limit=1) or Faculty.create({"code": "MI", "name": "MI"})
        cls.eco = Faculty.search([("code", "=", "SEGC")], limit=1) or Faculty.create({"code": "SEGC", "name": "SEGC"})
        cls.mod_a, cls.mod_b, cls.mod_eco = env["his.academic.module"].create(
            [
                {"code": "NDA10N", "name": "Need module A", "faculty_id": cls.mi.id, "hours_lecture": 1.5, "weeks": 14},
                {"code": "NDB10N", "name": "Need module B", "faculty_id": cls.mi.id, "hours_td": 1.5, "weeks": 14},
                {"code": "NDE10N", "name": "Need module Eco", "faculty_id": cls.eco.id},
            ]
        )
        cls.semester = env["his.academic.semester"].create(
            {"academic_year": "2026-2027", "season": "spring", "date_start": "2027-02-15", "date_end": "2027-06-30"}
        )

    def _pool_applicant(self, email, faculty=None, modules=None):
        app = (
            self.env["hr.applicant"]
            .sudo()
            .with_context(his_acad_form_filled=True)
            .create({"partner_name": email.split("@")[0], "email_from": email, "job_id": self.job.id})
        )
        app.write(
            {
                "his_acad_state": "in_pool",
                "his_acad_faculty_id": (faculty or self.mi).id,
                "his_acad_wish_ids": [
                    (0, 0, {"sequence": i, "module_id": m.id}) for i, m in enumerate(modules or [], 1)
                ],
            }
        )
        return app

    def _need(self, user=None, modules=None):
        modules = modules or (self.mod_a | self.mod_b)
        return (
            self.env["his.acad.need"]
            .with_user(user or self.users["pedagogy"])
            .create({"semester_id": self.semester.id, "faculty_id": self.mi.id, "module_ids": [(6, 0, modules.ids)]})
        )

    def _shortlist(self, need, apps, user=None):
        return (
            apps.with_user(user or self.users["hr"]).with_context(his_acad_need_id=need.id).action_his_acad_shortlist()
        )

    def _reason(self, records, method, reason, user):
        wizard = (
            self.env["his.acad.reason.wizard"]
            .with_user(user)
            .create({"res_model": records._name, "res_ids": records.ids, "method": method, "reason": reason})
        )
        return wizard.action_confirm()


@tagged("post_install", "-at_install")
class TestNeed(NeedMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._need_setup()

    def test_need_flow_submit_propose_validate(self):
        need = self._need()
        self.assertTrue(need.name.startswith("NEED/"))
        self.assertEqual(need.requester_id, self.users["pedagogy"])
        need.action_submit()
        self.assertEqual(need.state, "submitted")
        app = self._pool_applicant("a1@example.dz", modules=self.mod_a)
        self._shortlist(need, app)
        self.assertEqual(app.his_acad_state, "shortlisted")
        self.assertEqual(need.applicant_ids, app)
        need.with_user(self.users["hr"]).action_propose()
        self.assertEqual(need.state, "proposed")
        need.action_validate()
        self.assertEqual(need.state, "validated")
        steps = need.sudo().his_step_ids
        self.assertEqual(set(steps.mapped("step")), {"Need submitted", "List proposed", "List validated"})
        self.assertIn("Shortlisted", app.sudo().his_step_ids.mapped("step"))

    def test_refuse_needs_reason_and_back_to_proposal(self):
        need = self._need()
        need.action_submit()
        app = self._pool_applicant("a2@example.dz", modules=self.mod_a)
        self._shortlist(need, app)
        need.with_user(self.users["hr"]).action_propose()
        with self.assertRaises(UserError):
            need.action_refuse(reason="  ")
        self._reason(need, "action_refuse", "Not enough experience in algorithms", self.users["pedagogy"])
        self.assertEqual(need.state, "refused")
        line = need.sudo().his_step_ids.filtered(lambda s: s.decision == "rejected")
        self.assertEqual(line.reason, "Not enough experience in algorithms")
        app.with_user(self.users["hr"]).with_context(his_acad_need_id=need.id).action_his_acad_unshortlist()
        self.assertEqual(app.his_acad_state, "in_pool")
        self.assertFalse(need.applicant_ids)
        other = self._pool_applicant("a3@example.dz", modules=self.mod_b)
        self._shortlist(need, other)
        need.with_user(self.users["hr"]).action_propose()
        self.assertEqual(need.state, "proposed")

    def test_cancel_needs_reason_and_frees_the_shortlist(self):
        need = self._need()
        need.action_submit()
        app = self._pool_applicant("a4@example.dz", modules=self.mod_a)
        self._shortlist(need, app)
        with self.assertRaises(UserError):
            need.action_cancel(reason="")
        self._reason(need, "action_cancel", "Module moved to Campus+", self.users["hr"])
        self.assertEqual(need.state, "cancelled")
        self.assertEqual(app.his_acad_state, "in_pool")

    def test_only_programme_head_submits_and_validates(self):
        need = self._need()
        with self.assertRaises(AccessError):
            need.with_user(self.users["hr"]).action_submit()
        need.action_submit()
        self._shortlist(need, self._pool_applicant("a5@example.dz", modules=self.mod_a))
        need.with_user(self.users["hr"]).action_propose()
        with self.assertRaises(AccessError):
            need.with_user(self.users["hr"]).action_validate()
        with self.assertRaises(AccessError):
            self._need(user=self.users["hr"])

    def test_only_faculty_affairs_shortlists_and_proposes(self):
        need = self._need()
        need.action_submit()
        app = self._pool_applicant("a6@example.dz", modules=self.mod_a)
        with self.assertRaises(AccessError):
            self._shortlist(need, app, user=self.users["pedagogy"])
        self._shortlist(need, app)
        with self.assertRaises(AccessError):
            need.action_propose()
        for key in ("director", "quality", "campus"):
            with self.assertRaises(AccessError):
                self.env["his.acad.need"].with_user(self.users[key]).search([])

    def test_pool_action_filters_on_faculty_and_modules(self):
        need = self._need(modules=self.mod_a)
        need.action_submit()
        by_module = self._pool_applicant("p1@example.dz", faculty=self.eco, modules=self.mod_a)
        by_faculty = self._pool_applicant("p2@example.dz", faculty=self.mi)
        outside = self._pool_applicant("p3@example.dz", faculty=self.eco, modules=self.mod_eco)
        action = need.with_user(self.users["hr"]).action_open_pool()
        found = self.env["hr.applicant"].with_user(self.users["hr"]).search(action["domain"])
        self.assertIn(by_module, found)
        self.assertIn(by_faculty, found)
        self.assertNotIn(outside, found)
        self.assertEqual(action["context"]["his_acad_need_id"], need.id)

    def test_shortlist_only_from_pool_on_open_need(self):
        need = self._need()
        app = self._pool_applicant("a7@example.dz", modules=self.mod_a)
        with self.assertRaises(UserError):
            self._shortlist(need, app)  # need still draft
        need.action_submit()
        app.sudo().his_acad_state = "form_sent"
        with self.assertRaises(UserError):
            self._shortlist(need, app)

    def test_propose_without_applicant_refused(self):
        need = self._need()
        need.action_submit()
        with self.assertRaises(UserError):
            need.with_user(self.users["hr"]).action_propose()

    def test_steps_visible_to_both_groups(self):
        need = self._need()
        need.action_submit()
        self.env.invalidate_all()
        for key in ("pedagogy", "hr"):
            lines = self.env["his.acad.step"].with_user(self.users[key]).search([("res_model", "=", "his.acad.need")])
            self.assertTrue(lines, key)


@tagged("post_install", "-at_install")
class TestNeedReview(NeedMixin, HisAcadCase):
    """Revue 4.3."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._need_setup()

    def test_need_state_and_list_not_writable_by_hand(self):
        head, fa = self.users["pedagogy"], self.users["hr"]
        with self.assertRaises(AccessError):
            self.env["his.acad.need"].with_user(head).create(
                {
                    "semester_id": self.semester.id,
                    "faculty_id": self.mi.id,
                    "module_ids": [(6, 0, self.mod_a.ids)],
                    "state": "validated",
                }
            )
        need = self._need()
        app = self._pool_applicant("r1@example.dz", modules=self.mod_a)
        for user, vals in (
            (head, {"state": "validated"}),
            (head, {"applicant_ids": [(4, app.id)]}),
            (fa, {"requester_id": fa.id}),
            (fa, {"module_ids": [(5, 0, 0)]}),
        ):
            with self.subTest(vals=vals), self.assertRaises(AccessError):
                need.with_user(user).write(vals)

    def test_content_editable_in_draft_only(self):
        need = self._need()
        need.write({"skills": "SQL"})
        need.action_submit()
        with self.assertRaises(UserError):
            need.write({"module_ids": [(6, 0, self.mod_b.ids)]})

    def test_unshortlist_only_from_its_need(self):
        need_a = self._need()
        need_a.action_submit()
        app = self._pool_applicant("r2@example.dz", modules=self.mod_a)
        self._shortlist(need_a, app)
        self.assertEqual(app.his_acad_need_id, need_a)
        need_a.with_user(self.users["hr"]).action_propose()
        need_b = self._need()
        need_b.action_submit()
        with self.assertRaises(UserError):
            app.with_user(self.users["hr"]).with_context(his_acad_need_id=need_b.id).action_his_acad_unshortlist()
        self.assertEqual(app.his_acad_state, "shortlisted")

    def test_cancel_frees_only_its_own_shortlist(self):
        need_a = self._need()
        need_a.action_submit()
        app = self._pool_applicant("r3@example.dz", modules=self.mod_a)
        self._shortlist(need_a, app)
        need_b = self._need()
        need_b.action_submit()
        self._reason(need_b, "action_cancel", "Not needed any more", self.users["pedagogy"])
        self.assertEqual(app.his_acad_state, "shortlisted")
        self.assertEqual(app.his_acad_need_id, need_a)

    def test_wrong_state_transitions(self):
        head, fa = self.users["pedagogy"], self.users["hr"]
        need = self._need()
        with self.assertRaises(UserError):
            need.with_user(fa).action_propose()
        need.action_submit()
        with self.assertRaises(UserError):
            need.action_validate()
        with self.assertRaises(UserError):
            need.action_refuse(reason="Too early")
        app = self._pool_applicant("r4@example.dz", modules=self.mod_a)
        self._shortlist(need, app)
        with self.assertRaises(AccessError):
            app.with_user(head).with_context(his_acad_need_id=need.id).action_his_acad_unshortlist()
        need.with_user(fa).action_propose()
        with self.assertRaises(UserError):
            app.with_user(fa).with_context(his_acad_need_id=need.id).action_his_acad_unshortlist()
        self._reason(need, "action_cancel", "Course closed", head)
        with self.assertRaises(UserError):
            need.action_cancel(reason="Again")

    def test_cv_pool_call_is_not_editable_by_faculty_affairs(self):
        pool = self.env.ref("his_hr_academic.job_acad_pool")
        with self.assertRaises(AccessError):
            pool.with_user(self.users["hr"]).write({"name": "Renamed pool"})
