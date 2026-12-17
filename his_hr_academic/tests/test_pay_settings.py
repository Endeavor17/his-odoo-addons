from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisAcadCase


@tagged("post_install", "-at_install")
class TestPaySettings(HisAcadCase):
    def test_pay_settings_defaults(self):
        company = self.env["res.company"].create({"name": "Societe fictive paie"})
        self.assertEqual(company.his_acad_absence_hours, 1.5)
        # The real HR-04 (2026-12-14): an unfinished line is deducted on a pro rata basis.
        self.assertEqual(company.his_acad_short_progress, "pro_rata")
        self.assertEqual(self.env["his.acad.pay.settings"].create({}).short_progress, "pro_rata")

    def test_finance_group_sees_no_sheet_or_contract(self):
        finance = self.users["finance"]
        for model in ("his.acad.sheet", "his.acad.contract", "his.acad.import"):
            with self.assertRaises(AccessError, msg=model):
                self.env[model].with_user(finance).check_access("read")

    def test_attendance_tab_on_semester(self):
        semester = self.env["his.academic.semester"].create(
            {"academic_year": "2026-2027", "season": "fall", "date_start": "2026-10-17", "date_end": "2027-02-04"}
        )
        semester.his_acad_attendance_tab = "FALL 26 I COURSES TRACKING"
        self.assertEqual(semester.his_acad_attendance_tab, "FALL 26 I COURSES TRACKING")

    def test_faculty_affairs_save_pay_settings(self):
        wizard = (
            self.env["his.acad.pay.settings"]
            .with_user(self.users["hr"])
            .create({"absence_hours": 2, "short_progress": "pro_rata"})
        )
        wizard.action_save()
        company = self.env.company
        self.assertEqual((company.his_acad_absence_hours, company.his_acad_short_progress), (2, "pro_rata"))
        steps = self.env["his.acad.step"].search([("res_model", "=", "res.company"), ("res_id", "=", company.id)])
        self.assertEqual((steps.step, steps.user_id), ("Pay settings changed", self.users["hr"]))
        self.assertIn("1.5 -> 2", steps.reason)
        wizard.action_save()
        self.assertEqual(self.env["his.acad.step"].search_count([("res_model", "=", "res.company")]), 1, "no change")

    def test_others_cannot_save_pay_settings(self):
        for key in ("pedagogy", "finance"):
            with self.assertRaises(AccessError, msg=key):
                self.env["his.acad.pay.settings"].with_user(self.users[key]).create({"absence_hours": 9}).action_save()
        self.assertEqual(self.env.company.his_acad_absence_hours, 1.5)

    def test_agreement_not_readable_by_employees(self):
        with self.assertRaises(AccessError):
            self.env.company.with_user(self.plain).read(["his_acad_moustachir_agreement"])

    def test_settings_not_opened_by_others(self):
        # default_get se lit par RPC : il ne rend pas l'accord a qui n'est pas des Affaires professorales.
        for user in (self.plain, self.users["pedagogy"], self.users["finance"]):
            with self.assertRaises(AccessError, msg=user.login):
                self.env["his.acad.pay.settings"].with_user(user).default_get(["agreement"])
