import base64
from datetime import date

from odoo.exceptions import AccessError, UserError
from odoo.tests.common import freeze_time

from .common import FEB, MAR, HisPayCase


class TestExport(HisPayCase):
    def _csv(self, export):
        return base64.b64decode(export.file).decode().splitlines()

    def test_export_csv_rows(self):
        self._february()
        sheet, export = self._exported()
        lines = self._csv(export)
        self.assertEqual(lines[0], "matricule;period;rubric;quantity;origin_period")
        self.assertEqual(len(lines) - 1, len(sheet.line_ids))
        matricule = self.employee.matricule_institutionnel
        self.assertTrue(matricule)
        self.assertIn("%s;2027-02;R-ANNUAL;3.00;2027-02" % matricule, lines)
        self.assertEqual(export.user_id, self.payroll_user)
        self.assertTrue(sheet.exported)

    def test_export_requires_lock_rubric_and_payroll(self):
        sheet = self._sheet()
        with self.assertRaises(UserError):
            sheet.with_user(self.payroll_user).action_export()
        sheet.action_lock()
        with self.assertRaises(AccessError):
            sheet.with_user(self.attendance_user).action_export()
        self.item("worked_days").rubric_code = False
        with self.assertRaises(UserError):
            sheet.with_user(self.payroll_user).action_export()

    def test_correction_goes_out_as_catch_up(self):
        self._february()
        february, _export = self._exported()
        # Le justificatif arrive apres la paie : la direction RH rouvre fevrier.
        february.with_user(self.head_user).action_reopen("Late justification")
        unjustified = self.Anomaly.sudo().search([("work_date", "=", date(2027, 2, 2))])
        unjustified.write({"state": "accepted", "reason_id": self.env.ref("his_hr_time.reason_transport").id})
        with freeze_time("2027-04-05 10:00:00"):  # mars est fini
            march = self._locked(MAR)
        # Fevrier rouvert : ses rappels ne partent pas tant qu'il n'est pas reverrouille.
        with self.assertRaises(UserError):
            march.with_user(self.payroll_user).action_export()
        february.action_lock()
        with self.assertRaises(UserError):
            february.with_user(self.payroll_user).action_export()
        export = march.with_user(self.payroll_user).action_export()
        catch_up = export.row_ids.filtered(lambda r: r.origin_period == FEB)
        self.assertEqual(
            {(r.item_id, r.quantity) for r in catch_up},
            {(self.item("absence_unjustified"), -1), (self.item("absence_paid"), 1)},
        )
        self.assertIn("%s;2027-03;R-ABS_PAID;1.00;2027-02" % self.employee.matricule_institutionnel, self._csv(export))

    def test_months_exported_in_order(self):
        self._locked(FEB)
        with freeze_time("2027-04-05 10:00:00"):
            march = self._locked(MAR)
        with self.assertRaises(UserError):
            march.with_user(self.payroll_user).action_export()

    def test_month_exported_once(self):
        sheet, _export = self._exported()
        with self.assertRaises(UserError):
            sheet.with_user(self.payroll_user).action_export()
        self.assertEqual(len(sheet.export_ids), 1)

    def test_sheet_changes_by_its_buttons_only(self):
        sheet, _export = self._exported()
        for vals in ({"exported": False}, {"company_id": self.env.company.id}, {"line_ids": [(5, 0, 0)]}):
            with self.subTest(vals), self.assertRaisesRegex(AccessError, "through its buttons"):
                sheet.with_user(self.attendance_user).write(vals)
        with self.assertRaisesRegex(AccessError, "through its buttons"), self.cr.savepoint():
            self.Sheet.with_user(self.attendance_user).create({"month": date(2026, 12, 1), "force_reason": "x"})
        with self.assertRaisesRegex(AccessError, "through its buttons"), self.cr.savepoint():
            self.Sheet.with_user(self.attendance_user).with_context(default_state="locked").create(
                {"month": date(2026, 12, 1)}
            )

    def test_running_month_is_not_locked(self):
        sheet = self._sheet(MAR)  # le mois en cours du jeu d'essai
        with self.assertRaisesRegex(UserError, "once it has ended"):
            sheet.with_user(self.attendance_user).action_lock(force_reason="x")
