import base64
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError

from .common import HisLeaveCase


class TestSickness(HisLeaveCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.sick = ref("his_hr_leave.leave_type_sick")
        cls.accident = ref("his_hr_leave.leave_type_work_accident")
        cls.cert_type = ref("his_hr_leave.doc_type_absence_certificate")
        cls.today = fields.Date.today()

    def _declare(self, leave_type, start, end, with_file=True):
        leave = (
            self.env["hr.leave"]
            .with_user(self.employee_user)
            .create(
                {
                    "employee_id": self.employee.id,
                    "holiday_status_id": leave_type.id,
                    "request_date_from": start,
                    "request_date_to": end,
                }
            )
        )
        if with_file:
            # Comme le widget d'envoi : la piece est creee sur le conge.
            self.env["ir.attachment"].with_user(self.employee_user).create(
                {
                    "name": "certificate.jpg",
                    "datas": base64.b64encode(b"certificate scan"),
                    "res_model": "hr.leave",
                    "res_id": leave.id,
                }
            )
        return leave

    def _deadline(self, leave, kind):
        return (
            self.env["his.hr.deadline"]
            .sudo()
            .search([("res_model", "=", "hr.leave"), ("res_id", "=", leave.id), ("kind", "=", kind)])
        )

    def test_manager_cannot_read_certificate(self):
        leave = self._declare(self.sick, self.today + timedelta(days=1), self.today + timedelta(days=3))
        self.assertFalse(
            self.env["ir.attachment"].sudo().search([("res_model", "=", "hr.leave"), ("res_id", "=", leave.id)])
        )
        doc = self.env["his.hr.document"].sudo().search([("leave_id", "=", leave.id)])
        self.assertEqual(doc.type_id, self.cert_type)
        self.assertTrue(doc.file)
        attachments = (
            self.env["ir.attachment"].sudo().search([("res_model", "=", "his.hr.document"), ("res_id", "=", doc.id)])
        )
        self.assertTrue(attachments)
        # La responsable voit le conge (type, dates), jamais la piece.
        leave.with_user(self.manager_user).read(["holiday_status_id", "request_date_from"])
        with self.assertRaises(AccessError):
            doc.with_user(self.manager_user).read(["file"])
        with self.assertRaises(AccessError):
            attachments.with_user(self.manager_user).read(["datas"])
        for user in (self.admin_user, self.payroll_user, self.employee_user):
            doc.with_user(user).read(["file"])

    def test_late_declaration_flagged(self):
        late = self._declare(self.sick, self.today - timedelta(days=3), self.today)
        on_time = self._declare(self.sick, self.today + timedelta(days=5), self.today + timedelta(days=6))
        self.assertTrue(late.sudo().his_late)
        self.assertFalse(on_time.sudo().his_late)

    def test_conformity_plan_launched_for_admin(self):
        leave = self._declare(self.sick, self.today + timedelta(days=8), self.today + timedelta(days=9))
        summaries = leave.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user).mapped("summary")
        self.assertIn("Check the medical stamp", summaries)
        self.assertIn("List the procedures for this absence type", summaries)

    def test_not_conform_refuse_with_reason_notifies_employee(self):
        leave = self._declare(self.sick, self.today + timedelta(days=11), self.today + timedelta(days=12))
        action = leave.with_user(self.admin_user).action_his_refuse()
        wizard = (
            self.env["his.hr.leave.refuse.wizard"]
            .with_user(self.admin_user)
            .with_context(action["context"])
            .create({"reason": "Stamp unreadable"})
        )
        wizard.action_refuse()
        self.assertEqual(leave.state, "refuse")
        notified = leave.sudo().message_ids.filtered(lambda m: "Stamp unreadable" in (m.body or ""))
        self.assertIn(self.employee_user.partner_id, notified.partner_ids)

    def test_work_accident_deadline_48h(self):
        leave = self._declare(self.accident, self.today, self.today + timedelta(days=4))
        deadline = self._deadline(leave, "work_accident")
        self.assertEqual(deadline.date, self.today + timedelta(days=2))
        self.env["his.hr.deadline"]._cron_process()
        self.assertEqual(deadline.state, "alerted")
        leave.with_user(self.admin_user).action_his_work_accident_filed()
        self.assertEqual(deadline.state, "done")
        report = self.env.ref("his_hr_leave.action_report_work_accident")
        self.env["ir.actions.report"].with_user(self.admin_user)._render_qweb_pdf(report, leave.ids)
        # Numero de securite sociale et date de naissance : l'Administration RH seulement,
        # meme par l'adresse /report/ que le menu Imprimer ne montre pas.
        with self.assertRaisesRegex(AccessError, "not allowed to print"):
            self.env["ir.actions.report"].with_user(self.manager_user)._render_qweb_html(report, leave.ids)

    def test_return_visit_deadline_and_manager_activity(self):
        long_leave = self._declare(self.sick, self.today + timedelta(days=20), self.today + timedelta(days=49))
        long_leave.with_user(self.admin_user).action_approve()
        deadline = self._deadline(long_leave, "return_visit")
        self.assertEqual(deadline.date, long_leave.request_date_to)
        self.assertEqual(deadline.alert_days, 5)
        prepare = long_leave.sudo().activity_ids.filtered(lambda a: a.user_id == self.manager_user)
        self.assertTrue(any("Prepare the return" in (s or "") for s in prepare.mapped("summary")))

        short_leave = self._declare(self.sick, self.today + timedelta(days=60), self.today + timedelta(days=62))
        short_leave.with_user(self.admin_user).action_approve()
        self.assertFalse(self._deadline(short_leave, "return_visit"))

        long_leave.sudo().with_context(his_refuse_reason="Cancelled by HR").action_refuse()
        self.assertEqual(deadline.state, "cancelled")

    def test_visit_result_closes_deadlines_and_shows_fitness(self):
        leave = self._declare(self.sick, self.today + timedelta(days=70), self.today + timedelta(days=99))
        leave.with_user(self.admin_user).action_approve()
        return_dl = self._deadline(leave, "return_visit")
        hiring_dl = self.env["his.hr.deadline"]._his_sync(
            self.employee, "medical_visit", self.today + timedelta(days=5), self.employee
        )
        visit = (
            self.env["his.hr.medical.visit"]
            .with_user(self.admin_user)
            .create({"employee_id": self.employee.id, "kind": "return", "date": self.today})
        )
        visit.write({"result": "fit_restricted", "restrictions": "No lifting"})
        self.assertEqual(return_dl.state, "done")
        self.assertEqual(hiring_dl.state, "done")
        self.assertEqual(self.employee.with_user(self.manager_user).his_fitness, "fit_restricted")
        with self.assertRaises(AccessError):
            visit.with_user(self.manager_user).read(["restrictions"])

    def test_checklist_rh_invisible_au_responsable_et_au_salarie(self):
        """Audit UX RH, bug 9 : la responsable voit le type et les dates,
        pas la liste de controle interne de la RH."""
        leave = self._declare(self.sick, self.today + timedelta(days=130), self.today + timedelta(days=131))
        hr_acts = leave.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user)
        self.assertTrue(hr_acts)
        for user in (self.manager_user, self.employee_user):
            self.env.invalidate_all()
            seen = leave.with_user(user).activity_ids
            self.assertFalse(seen & hr_acts, user.name)
            self.assertFalse(self.env["mail.activity"].with_user(user).search([("id", "in", hr_acts.ids)]), user.name)
        # La RH les voit toutes, meme quand elle encadre aussi une equipe.
        self.admin_user.group_ids = [(4, self.env.ref("his_hr_dossier.group_hr_team_manager").id)]
        self.env.invalidate_all()
        self.assertEqual(leave.with_user(self.admin_user).activity_ids & hr_acts, hr_acts)

    def test_checklist_faite_reste_invisible(self):
        """Relecture finale, bug 9 : une tache de la RH faite postait son resultat
        dans le fil du conge, lisible par la responsable et le salarie."""
        leave = self._declare(self.sick, self.today + timedelta(days=140), self.today + timedelta(days=141))
        hr_act = leave.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user)[:1]
        hr_act.with_user(self.admin_user).action_feedback(feedback="Cachet OK, Dr X")
        done = leave.sudo().message_ids.filtered(lambda m: "Cachet OK" in (m.body or ""))
        self.assertTrue(done)
        for user in (self.manager_user, self.employee_user):
            self.env.invalidate_all()
            self.assertFalse(leave.with_user(user).message_ids & done, user.name)
            self.assertFalse(self.env["mail.message"].with_user(user).search([("id", "in", done.ids)]), user.name)
        self.env.invalidate_all()
        self.assertEqual(leave.with_user(self.admin_user).message_ids & done, done)

    def test_avis_au_responsable_dans_sa_langue(self):
        """Audit UX RH, bug 13 : l'avis d'absence partait dans la langue du salarie."""
        from odoo.addons.his_hr_dossier.tests.common import his_french

        his_french(self, "his_hr_leave")
        self.manager_user.lang = "fr_FR"
        self.employee_user.lang = "en_US"
        leave = self._declare(self.sick, self.today + timedelta(days=140), self.today + timedelta(days=141))
        msg = self.env["mail.message"].search(
            [
                ("model", "=", "hr.leave"),
                ("res_id", "=", leave.id),
                ("partner_ids", "in", self.manager_user.partner_id.ids),
            ]
        )
        self.assertIn("Absence de", msg.subject)
