from datetime import date, datetime, timedelta

from odoo import fields

from .common import HisLeaveCase


class TestLeave(HisLeaveCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.annual = ref("his_hr_leave.leave_type_annual")
        cls.unpaid = ref("his_hr_leave.leave_type_unpaid")
        cls.sick = ref("his_hr_leave.leave_type_sick")
        cls.cert_type = ref("his_hr_leave.doc_type_leave_certificate")
        cls.env["hr.leave.allocation"].create(
            {
                "employee_id": cls.employee.id,
                "holiday_status_id": cls.annual.id,
                "number_of_days": 30,
                "date_from": date(2027, 1, 1),
                "date_to": date(2027, 12, 31),
            }
        ).action_approve()

    def _leave(self, leave_type, start, end, user=None, **kw):
        vals = {
            "employee_id": self.employee.id,
            "holiday_status_id": leave_type.id,
            "request_date_from": start,
            "request_date_to": end,
        }
        vals.update(kw)
        return self.env["hr.leave"].with_user(user or self.employee_user).create(vals)

    # --- Jours calendaires ---------------------------------------------------

    def test_calendar_days_skip_public_holiday(self):
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Public holiday",
                "date_from": datetime(2027, 3, 10, 0, 0),
                "date_to": datetime(2027, 3, 10, 23, 59, 59),
                "company_id": self.env.company.id,
            }
        )
        # Dimanche 7 au samedi 13 mars 2027 : 7 jours, dont un ferie.
        leave = self._leave(self.unpaid, date(2027, 3, 7), date(2027, 3, 13))
        self.assertEqual(leave.number_of_days, 6)
        self.unpaid.include_public_holidays_in_duration = True
        leave._compute_duration()
        self.assertEqual(leave.number_of_days, 7)
        half = self._leave(
            self.unpaid,
            date(2027, 3, 22),
            date(2027, 3, 22),
            request_date_from_period="am",
            request_date_to_period="am",
        )
        self.assertEqual(half.number_of_days, 0.5)

    # --- Approbation ---------------------------------------------------------

    def test_annual_needs_manager_only(self):
        leave = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 8))
        leave.with_user(self.manager_user).action_approve()
        self.assertEqual(leave.state, "validate")

    def test_unpaid_needs_manager_then_hr(self):
        leave = self._leave(self.unpaid, date(2027, 4, 11), date(2027, 4, 12))
        leave.with_user(self.manager_user).action_approve()
        self.assertEqual(leave.state, "validate1")
        leave.with_user(self.admin_user).action_approve()
        self.assertEqual(leave.state, "validate")

    def test_hr_step_falls_back_to_admin_holder(self):
        leave = self._leave(self.sick, date(2027, 5, 2), date(2027, 5, 4))
        approval = self.env.ref("hr_holidays.mail_act_leave_approval")
        activities = leave.sudo().activity_ids.filtered(lambda a: a.activity_type_id == approval)
        self.assertEqual(activities.user_id, self.admin_user)

    def test_refuse_requires_reason(self):
        leave = self._leave(self.annual, date(2027, 4, 18), date(2027, 4, 19))
        action = leave.with_user(self.manager_user).action_his_refuse()
        self.assertEqual(action["res_model"], "his.hr.leave.refuse.wizard")
        self.assertEqual(leave.state, "confirm")
        wizard = (
            self.env["his.hr.leave.refuse.wizard"]
            .with_user(self.manager_user)
            .with_context(action["context"])
            .create({"reason": "Inventory week"})
        )
        wizard.action_refuse()
        self.assertEqual(leave.state, "refuse")
        self.assertTrue(any("Inventory week" in (m.body or "") for m in leave.sudo().message_ids))

    def test_approval_reminder_then_escalation(self):
        leave = self._leave(self.annual, date(2027, 6, 6), date(2027, 6, 7))
        Leave = self.env["hr.leave"]

        def age(hours):
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE hr_leave SET create_date = %s WHERE id = %s",
                [fields.Datetime.now() - timedelta(hours=hours), leave.id],
            )
            self.env.invalidate_all()

        def summaries(user):
            return leave.sudo().activity_ids.filtered(lambda a: a.user_id == user).mapped("summary")

        age(49)
        Leave._cron_his_approval_deadline()
        self.assertTrue(any("Reminder" in (s or "") for s in summaries(self.manager_user)))
        self.assertFalse(any("Escalation" in (s or "") for s in summaries(self.admin_user)))
        age(97)
        Leave._cron_his_approval_deadline()
        self.assertTrue(any("Escalation" in (s or "") for s in summaries(self.admin_user)))
        count = len(leave.sudo().activity_ids)
        Leave._cron_his_approval_deadline()
        self.assertEqual(len(leave.sudo().activity_ids), count)

    # --- Titre de conge et registre --------------------------------------------

    def test_certificate_on_validation(self):
        leave = self._leave(self.annual, date(2027, 7, 4), date(2027, 7, 8))
        leave.with_user(self.manager_user).action_approve()
        doc = leave.sudo().his_certificate_document_id
        self.assertEqual(doc.type_id, self.cert_type)
        self.assertEqual(doc.employee_id, self.employee)
        self.assertTrue(doc.file)
        mails = self.env["mail.mail"].sudo().search([("model", "=", "hr.leave"), ("res_id", "=", leave.id)])
        self.assertTrue(mails.filtered(lambda m: m.attachment_ids))
        # La salariee lit son titre (type visible du salarie).
        doc.with_user(self.employee_user).read(["file_name"])

    def test_certificate_shows_the_displayed_matricule(self):
        """Audit UX RH, bug 17 : un seul format, celui sans cle de controle."""
        emp = self.employee.sudo()
        self.assertTrue(emp.matricule_affiche)
        self.assertNotEqual(emp.matricule_affiche, emp.matricule_institutionnel)
        leave = self._leave(self.annual, date(2027, 9, 5), date(2027, 9, 6))
        leave.with_user(self.manager_user).action_approve()
        html = self.env["ir.actions.report"]._render_qweb_html("his_hr_leave.report_leave_certificate", leave.ids)[0]
        self.assertIn(emp.matricule_affiche.encode(), html)
        self.assertNotIn(emp.matricule_institutionnel.encode(), html)

    def test_certificate_in_the_employee_language(self):
        """Audit UX RH, bugs 8 et 18 : le titre de conge suivait la langue de qui approuve."""
        from odoo.addons.his_hr_dossier.tests.common import his_french

        his_french(self, "his_hr_leave")
        # L'etablissement en anglais : seule la langue de la salariee peut donner du francais.
        self.env["ir.config_parameter"].sudo().set_param("his_hr.default_lang", "en_US")
        self.employee_user.lang = "fr_FR"
        self.manager_user.lang = "en_US"
        leave = self._leave(self.annual, date(2027, 9, 12), date(2027, 9, 13))
        leave.with_user(self.manager_user).action_approve()
        self.assertTrue(leave.sudo().his_certificate_document_id.file_name.startswith("Titre de congé"))
        # Relecture finale : le courriel aussi, pas seulement la piece jointe.
        mail = self.env["mail.mail"].sudo().search([("model", "=", "hr.leave"), ("res_id", "=", leave.id)], limit=1)
        self.assertEqual(mail.subject, "Votre titre de congé")

    def test_certificate_regenerated_not_duplicated(self):
        leave = self._leave(self.annual, date(2027, 8, 1), date(2027, 8, 3))
        leave.with_user(self.manager_user).action_approve()
        leave.sudo().action_back_to_approval()
        leave.with_user(self.manager_user).action_approve()
        docs = self.env["his.hr.document"].sudo().search([("type_id", "=", self.cert_type.id)])
        self.assertEqual(len(docs.filtered(lambda d: d.leave_id == leave)), 1)

    def test_register_lists_validated_leaves_in_period(self):
        inside = self._leave(self.annual, date(2027, 9, 5), date(2027, 9, 6))
        inside.with_user(self.manager_user).action_approve()
        waiting = self._leave(self.annual, date(2027, 9, 12), date(2027, 9, 13))
        outside = self._leave(self.annual, date(2027, 11, 7), date(2027, 11, 8))
        outside.with_user(self.manager_user).action_approve()
        wizard = self.env["his.hr.leave.register"].create({"date_from": date(2027, 9, 1), "date_to": date(2027, 9, 30)})
        values = self.env["report.his_hr_leave.report_leave_register"]._get_report_values(wizard.ids)
        self.assertIn(inside, values["leaves"])
        self.assertNotIn(waiting, values["leaves"])
        self.assertNotIn(outside, values["leaves"])
