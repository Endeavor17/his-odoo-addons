import base64

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_interview import InterviewMixin


@tagged("post_install", "-at_install")
class TestSheet(InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._need_setup()

    def _prepare(self, app, user=None):
        app.with_user(user or self.users["hr"]).action_his_acad_prepare_sheet()
        return self.env["his.acad.sheet"].search([("applicant_id", "=", app.id)])

    def _send(self, sheet, accept=None):
        self._send_offer(sheet, accept=accept)

    def test_prepare_sheet_prefills_from_need_and_wishes(self):
        need, app = self._validated()
        sheet = self._prepare(app)
        self.assertEqual(sheet.state, "draft")
        self.assertEqual(
            (sheet.need_id, sheet.semester_id, sheet.source), (need, self.semester, "classroom_recruitment")
        )
        self.assertEqual(sheet.line_ids.module_id, self.mod_a)
        self.assertEqual(
            (sheet.line_ids.hours_lecture, sheet.line_ids.weeks, sheet.line_ids.mode), (1.5, 14, "classroom")
        )
        self.assertEqual(self._prepare(app), sheet, "one draft sheet per applicant")

    def test_prepare_without_matching_wish_takes_need_modules(self):
        _need, app = self._validated(email="v2@example.dz", modules=self.mod_eco)
        sheet = self._prepare(app, user=self.users["pedagogy"])
        self.assertEqual(sheet.line_ids.module_id, self.mod_a | self.mod_b)

    def test_academic_groups_read_a_sheet_with_a_person(self):
        # Faculty Affairs and programme heads have no read on persons: the list and the form
        # of a sheet (FLP, renewal or sent sheet) must still open.
        person = self.env["his.person"].create({"name": "Sheet Reader Teacher", "type_personne": "enseignant"})
        sheet = (
            self.env["his.acad.sheet"]
            .sudo()
            .create({"person_id": person.id, "semester_id": self.semester.id, "source": "flp"})
        )
        for key in ("hr", "pedagogy"):
            self.env.invalidate_all()  # the cache is shared between users: read the person again
            self.assertEqual(sheet.with_user(self.users[key]).teacher_name, "Sheet Reader Teacher")

    def test_planned_hours(self):
        _need, app = self._validated(email="v3@example.dz")
        line = self._prepare(app).line_ids
        line.write({"hours_lecture": 1.5, "hours_td": 1.5, "hours_tp": 0, "weeks": 14})
        self.assertEqual(line.planned_hours, 42)

    def test_send_mails_the_offer_and_moves_applicant(self):
        need, app = self._validated(email="v4@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        sheet = self._prepare(app)
        self._send(sheet)
        self.assertEqual(sheet.state, "sent")
        self.assertEqual(app.his_acad_state, "sheet_sent")
        self.assertTrue(base64.b64decode(sheet.sudo().offer_pdf).startswith(b"%PDF"))
        mail = (
            self.env["mail.mail"]
            .sudo()
            .search(
                [
                    ("email_to", "ilike", "v4@example.dz"),
                    ("attachment_ids.name", "=", f"HR-03_{sheet.offer_number}.pdf"),
                ]
            )
        )
        self.assertEqual(len(mail), 1)
        self.assertIn(f"/his/acad/offer/{sheet.sudo().offer_token}", mail.body_html)
        self.assertIn("Offer sent", sheet.sudo().his_step_ids.mapped("step"))
        self.assertEqual(need.state, "validated", "an offer without answer covers nothing")
        sheet.sudo()._his_answer(True)
        self.assertEqual(need.state, "covered")
        self.assertTrue(sheet.activity_ids.filtered(lambda a: a.user_id == self.users["hr"]))

    def test_send_needs_a_line_and_a_person(self):
        _need, app = self._validated(email="v5@example.dz")
        sheet = self._prepare(app)
        person = (
            self.env["his.person"]
            .sudo()
            .create({"name": app.partner_name, "email_personnel": "v5@example.dz", "type_personne": "candidat"})
        )
        app.sudo().his_staff_suggested_person_id = person
        with self.assertRaises(UserError):
            self._send(sheet)
        app.with_user(self.users["hr"]).action_his_acad_use_suggested_person()
        self.assertEqual(app.sudo().his_staff_person_id, person)
        sheet.line_ids.unlink()
        with self.assertRaises(UserError):
            self._send(sheet)

    def test_new_person_button(self):
        _need, app = self._validated(email="v6@example.dz")
        person = (
            self.env["his.person"]
            .sudo()
            .create({"name": app.partner_name, "email_personnel": "v6@example.dz", "type_personne": "candidat"})
        )
        app.sudo().his_staff_suggested_person_id = person
        app.with_user(self.users["hr"]).action_his_acad_new_person()
        self.assertTrue(app.sudo().his_staff_person_id)
        self.assertNotEqual(app.sudo().his_staff_person_id, person)

    def test_need_covered_when_all_modules_accepted(self):
        need, app = self._validated(email="v7@example.dz", need_modules=self.mod_a | self.mod_b)
        app.sudo()._his_link_person()
        sheet = self._prepare(app)
        sheet.line_ids.filtered(lambda line: line.module_id == self.mod_b).unlink()
        self._send(sheet, accept=True)
        self.assertEqual(need.state, "validated", "module B is still uncovered")

    def test_sent_sheet_is_frozen(self):
        _need, app = self._validated(email="v8@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        sheet = self._prepare(app)
        with self.assertRaises(AccessError):
            sheet.with_user(self.users["hr"]).write({"state": "sent"})
        self._send(sheet)
        with self.assertRaises(UserError):
            sheet.line_ids.with_user(self.users["pedagogy"]).write({"weeks": 10})

    def test_sheet_print_needs_the_groups(self):
        _need, app = self._validated(email="v9@example.dz")
        sheet = self._prepare(app)
        report = self.env.ref("his_hr_academic.report_acad_sheet")
        for user in (self.plain, self.users["director"], self.users["pedagogy"]):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                self.env["ir.actions.report"].with_user(user).sudo()._render_py3o(report, sheet.ids)

    def test_others_cannot_prepare_or_send(self):
        _need, app = self._validated(email="v10@example.dz")
        with self.assertRaises(AccessError):
            app.with_user(self.users["quality"]).action_his_acad_prepare_sheet()

    # --- revue 4.5 -------------------------------------------------------------------------

    def _suggested(self, app, email):
        person = (
            self.env["his.person"]
            .sudo()
            .create({"name": app.partner_name, "email_personnel": email, "type_personne": "candidat"})
        )
        app.sudo().his_staff_suggested_person_id = person
        return person

    def test_identity_buttons_refuse_staff_applicants(self):
        job = self.env["hr.job"].create({"name": "Staff job (identity test)"})
        staff = self.env["hr.applicant"].sudo().create({"partner_name": "Staff Two", "job_id": job.id})
        self._suggested(staff, "staff2@example.dz")
        for method in ("action_his_acad_use_suggested_person", "action_his_acad_new_person"):
            with self.subTest(method=method), self.assertRaises(AccessError):
                getattr(staff.with_user(self.users["hr"]), method)()
            self.env.invalidate_all()
            self.assertFalse(staff.sudo().his_staff_person_id)

    def test_academic_groups_see_the_person_fields(self):
        _need, app = self._validated(email="v11@example.dz")
        person = self._suggested(app, "v11@example.dz")
        self.env.invalidate_all()
        for key in ("hr", "pedagogy"):
            spec = {"his_acad_suggested_person_id": {"fields": {"display_name": {}}}, "his_acad_person_id": {}}
            data = app.with_user(self.users[key]).web_read(spec)[0]
            self.assertEqual(data["his_acad_suggested_person_id"]["id"], person.id, key)

    def test_line_cannot_move_into_a_sent_sheet(self):
        _need, app = self._validated(email="v12@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        sent = self._prepare(app)
        self._send(sent)
        _need2, app2 = self._validated(email="v13@example.dz", need_modules=self.mod_a)
        draft = self._prepare(app2)
        with self.assertRaises(UserError):
            draft.line_ids.with_user(self.users["pedagogy"]).write({"sheet_id": sent.id})
        self.env.invalidate_all()
        self.assertEqual(len(sent.line_ids), 1)

    def test_no_sheet_on_a_cancelled_need(self):
        need, app = self._validated(email="v14@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        sheet = self._prepare(app)
        need.with_user(self.users["pedagogy"]).action_cancel(reason="Module closed")
        with self.assertRaises(UserError):
            self._send(sheet)
        sheet.sudo().unlink()
        with self.assertRaises(UserError):
            self._prepare(app)

    def test_sheet_mail_in_the_teachers_language(self):
        if "fr_FR" not in dict(self.env["res.lang"].get_installed()):
            self.skipTest("French not installed")
        _need, app = self._validated(email="v15@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        self.users["pedagogy"].sudo().lang = "en_US"
        self._send(self._prepare(app))
        mail = self.env["mail.mail"].sudo().search([("email_to", "ilike", "v15@example.dz")], order="id desc", limit=1)
        self.assertTrue(mail.subject.startswith("Votre offre d'enseignement"), mail.subject)

    def test_line_is_created_without_a_rate_or_a_contract(self):
        _need, app = self._validated(email="v9@example.dz")
        sheet = self._prepare(app)
        vals = {"sheet_id": sheet.id, "module_id": self.mod_b.id, "mode": "classroom", "weeks": 12}
        Line = self.env["his.acad.sheet.line"].with_user(self.users["hr"])
        for key, value in (("hourly_rate", 1_000_000), ("flp_done", True), ("att_progress", 1)):
            with self.subTest(key), self.assertRaises(AccessError), self.cr.savepoint():
                Line.with_context(**{f"default_{key}": value}).create(vals)
        self.assertTrue(Line.create(vals))

    def test_sheet_line_and_semester_steering(self):
        person = self.env["his.person"].create({"name": "Steering Teacher", "type_personne": "enseignant"})
        sheet = self.env["his.acad.sheet"].create(
            {"person_id": person.id, "semester_id": self.semester.id, "source": "classroom_recruitment"}
        )
        line = self.env["his.acad.sheet.line"].create({"sheet_id": sheet.id, "module_id": self.mod_a.id})
        for vals in ({"rate_family": "flipped_content"}, {"planned_hours": 999}):
            with self.assertRaises(AccessError, msg=str(vals)), self.cr.savepoint():
                line.with_user(self.users["pedagogy"]).write(vals)
        for vals in ({"renewal_deadline": "2030-01-01"}, {"his_acad_attendance_tab": "X"}):
            with self.assertRaises(AccessError, msg=str(vals)), self.cr.savepoint():
                self.semester.with_user(self.users["pedagogy"]).write(vals)
        self.semester.with_user(self.users["hr"]).write({"renewal_deadline": "2030-01-01"})
