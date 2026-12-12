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

    def _send(self, sheet, user=None):
        sheet.with_user(user or self.users["pedagogy"]).action_send()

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

    def test_planned_hours(self):
        _need, app = self._validated(email="v3@example.dz")
        line = self._prepare(app).line_ids
        line.write({"hours_lecture": 1.5, "hours_td": 1.5, "hours_tp": 0, "weeks": 14})
        self.assertEqual(line.planned_hours, 42)

    def test_send_mails_pdf_and_moves_applicant(self):
        need, app = self._validated(email="v4@example.dz", need_modules=self.mod_a)
        app.sudo()._his_link_person()
        sheet = self._prepare(app)
        self._send(sheet)
        self.assertEqual(sheet.state, "sent")
        self.assertEqual(app.his_acad_state, "sheet_sent")
        pdf = self.env["ir.attachment"].search([("res_model", "=", "his.acad.sheet"), ("res_id", "=", sheet.id)])
        self.assertEqual(len(pdf), 1)
        self.assertTrue(base64.b64decode(pdf.datas).startswith(b"%PDF"))
        self.assertTrue(pdf.name.startswith("teaching_sheet_"))
        mail = (
            self.env["mail.mail"]
            .sudo()
            .search([("email_to", "ilike", "v4@example.dz"), ("attachment_ids", "in", pdf.ids)])
        )
        self.assertTrue(mail)
        self.assertTrue(sheet.activity_ids.filtered(lambda a: a.user_id == self.users["hr"]))
        self.assertIn("Sheet sent", sheet.sudo().his_step_ids.mapped("step"))
        self.assertEqual(need.state, "covered")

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

    def test_need_covered_when_all_modules_sent(self):
        need, app = self._validated(email="v7@example.dz", need_modules=self.mod_a | self.mod_b)
        app.sudo()._his_link_person()
        sheet = self._prepare(app)
        sheet.line_ids.filtered(lambda line: line.module_id == self.mod_b).unlink()
        self._send(sheet)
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
        for user in (self.plain, self.users["director"]):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                self.env["ir.actions.report"].with_user(user).sudo()._render_py3o(report, sheet.ids)

    def test_others_cannot_prepare_or_send(self):
        _need, app = self._validated(email="v10@example.dz")
        with self.assertRaises(AccessError):
            app.with_user(self.users["quality"]).action_his_acad_prepare_sheet()
