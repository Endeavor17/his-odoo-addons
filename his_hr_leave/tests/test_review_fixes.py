"""Les constats de la revue finale (C1, C2, I1-I4), chacun reproduit."""

import base64
import secrets
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError

from .common import HisLeaveCase


class TestReviewFixes(HisLeaveCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.sick = ref("his_hr_leave.leave_type_sick")
        cls.exceptional = ref("his_hr_leave.leave_type_exceptional")
        cls.annual = ref("his_hr_leave.leave_type_annual")
        cls.today = fields.Date.today()

    def _leave(self, leave_type, days_ahead=10, length=2):
        return (
            self.env["hr.leave"]
            .with_user(self.employee_user)
            .create(
                {
                    "employee_id": self.employee.id,
                    "holiday_status_id": leave_type.id,
                    "request_date_from": self.today + timedelta(days=days_ahead),
                    "request_date_to": self.today + timedelta(days=days_ahead + length),
                }
            )
        )

    def _scan(self, model, res_id):
        return (
            self.env["ir.attachment"]
            .with_user(self.employee_user)
            .create({"name": "scan.jpg", "datas": base64.b64encode(b"scan"), "res_model": model, "res_id": res_id})
        )

    # C1 : la piece passee par le chatter ne reste pas sur le message.
    def test_chatter_certificate_never_reaches_manager(self):
        leave = self._leave(self.sick)
        scan = self._scan("mail.compose.message", 0)
        leave.with_user(self.employee_user).message_post(body="My certificate", attachment_ids=[scan.id])
        messages = self.env["mail.message"].sudo().search([("model", "=", "hr.leave"), ("res_id", "=", leave.id)])
        self.assertFalse(messages.attachment_ids)
        self.assertFalse(leave.sudo().message_main_attachment_id)
        doc = self.env["his.hr.document"].sudo().search([("leave_id", "=", leave.id)])
        self.assertEqual((scan.sudo().res_model, scan.sudo().res_id), ("his.hr.document", doc.id))

    # C2 : la fiche papier ne reprend jamais un compte deja utilise ou a droits.
    def test_first_login_refuses_used_or_privileged_accounts(self):
        Wizard = self.env["his.hr.first.login"].with_user(self.admin_user)
        used = self.env["hr.employee"].create({"name": "Used Account", "work_email": "used@his.test"})
        user, _r = used._his_ensure_user()
        known = secrets.token_urlsafe(12)
        user.password = known
        # Une connexion passee : le journal des connexions, en SQL (reserve au systeme).
        self.env.flush_all()
        self.env.cr.execute(
            "INSERT INTO res_users_log (create_uid, write_uid, create_date, write_date) VALUES (%s, %s, now(), now())",
            [user.id, user.id],
        )
        self.env.invalidate_all()
        with self.assertRaises(UserError):
            Wizard.create({"employee_ids": [(6, 0, used.ids)]}).action_print()
        self.env["res.users"].with_user(user)._check_credentials(
            {"login": user.login, "password": known, "type": "password"}, {"interactive": False}
        )
        # Jamais connecte, mais avec un role RH : pas de fiche papier non plus.
        hr_emp = self.env["hr.employee"].search([("user_id", "=", self.head_user.id)])
        with self.assertRaises(UserError):
            Wizard.create({"employee_ids": [(6, 0, hr_emp.ids)]}).action_print()

    # I1 : le refus natif reste un refus (appels internes, tableau, calendrier).
    def test_native_refuse_still_works(self):
        leave = self._leave(self.exceptional, days_ahead=30)
        leave.with_user(self.manager_user).action_refuse()
        self.assertEqual(leave.state, "refuse")

    def test_views_open_the_reason_wizard(self):
        for xmlid in (
            "hr_holidays.hr_leave_view_form",
            "hr_holidays.hr_leave_view_tree",
            "hr_holidays.hr_leave_view_kanban",
        ):
            view = self.env.ref(xmlid)
            arch = self.env["hr.leave"].get_view(view_id=view.id, view_type=view.type)["arch"]
            self.assertNotIn('name="action_refuse"', arch, xmlid)
            self.assertIn('name="action_his_refuse"', arch, xmlid)

    # I2 : les types natifs ne contournent pas les regles HIS.
    def test_native_leave_types_archived(self):
        for xmlid in (
            "hr_holidays.leave_type_paid_time_off",
            "hr_holidays.leave_type_sick_time_off",
            "hr_holidays.leave_type_compensatory_days",
            "hr_holidays.leave_type_unpaid",
        ):
            self.assertFalse(self.env.ref(xmlid).active, xmlid)

    # I3 : le salarie voit son acquis, la responsable l'aptitude de son equipe.
    def test_employee_reads_own_accruing_on_profile(self):
        own = self.employee_user.with_user(self.employee_user).read(["his_annual_accruing"])[0]
        self.assertEqual(own["his_annual_accruing"], self.employee.sudo().his_annual_accruing)
        self.assertGreater(own["his_annual_accruing"], 0)
        other = self.employee_user.with_user(self.manager_user).read(["his_annual_accruing"])[0]
        self.assertEqual(other["his_annual_accruing"], 0)

    def test_manager_reads_team_fitness_on_public_profile(self):
        self.env["his.hr.medical.visit"].create(
            {"employee_id": self.employee.id, "kind": "periodic", "date": self.today, "result": "fit"}
        )
        public = self.env["hr.employee.public"]
        self.assertEqual(
            public.with_user(self.manager_user).browse(self.employee.id).read(["his_fitness"])[0]["his_fitness"], "fit"
        )
        stranger = public.with_user(self.employee_user).browse(self.manager_emp.id).read(["his_fitness"])[0]
        self.assertFalse(stranger["his_fitness"])
        colleague = public.with_user(self.employee_user).browse(self.employee.id).read(["his_fitness"])[0]
        self.assertFalse(colleague["his_fitness"])

    def test_manager_reads_no_fitness_outside_team(self):
        outsider = self.env["hr.employee"].create({"name": "Omar Autre Equipe"})
        visits = self.env["his.hr.medical.visit"]
        for emp in (self.employee, outsider):
            visits.create({"employee_id": emp.id, "kind": "periodic", "date": self.today, "result": "unfit"})
        employees = self.env["hr.employee"].with_user(self.manager_user)
        self.assertEqual(employees.browse(self.employee.id).his_fitness, "unfit")
        self.assertFalse(employees.browse(outsider.id).his_fitness)
        self.assertFalse(employees.browse(outsider.id).his_fitness_date)
        self.assertEqual(self.env["hr.employee"].with_user(self.admin_user).browse(outsider.id).his_fitness, "unfit")

    # I4 : un conge bascule en arret apres coup suit le parcours d'un arret.
    def test_switching_to_sick_moves_certificate(self):
        leave = self._leave(self.exceptional, days_ahead=40)
        scan = self._scan("hr.leave", leave.id)
        self.assertEqual(scan.sudo().res_model, "hr.leave")
        leave.with_user(self.employee_user).write({"holiday_status_id": self.sick.id})
        self.assertEqual(scan.sudo().res_model, "his.hr.document")
        summaries = leave.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user).mapped("summary")
        self.assertIn("Check the medical stamp", summaries)
