from datetime import date, datetime, timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError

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

    # ------------------------------------------------------------------
    # Personne ne decide de son propre conge ; la direction decide pour la RH
    # ------------------------------------------------------------------

    def _hr_leave(self, user, leave_type=None):
        return self._leave(
            leave_type or self.sick, date(2027, 4, 5), date(2027, 4, 6), user=user, employee_id=user.employee_id.id
        )

    def test_hr_leave_is_decided_by_the_director(self):
        for user, colleague in ((self.admin_user, self.head_user), (self.head_user, self.admin_user)):
            with self.subTest(user.name):
                leave = self._hr_leave(user)
                for someone in (user, colleague):
                    self.assertFalse(leave.with_user(someone).can_validate)
                    with self.assertRaises(UserError):
                        leave.with_user(someone).action_approve()
                    with self.assertRaises(UserError):
                        leave.with_user(someone).write({"state": "validate"})
                self.assertEqual(leave.state, "confirm")
                self.assertEqual(leave._get_responsible_for_approval(), self.env.company._his_hr_user("director"))
                self.assertTrue(leave.with_user(self.director_user).can_validate)
                leave.with_user(self.director_user).action_approve()
                self.assertEqual(leave.state, "validate")
                for someone in (user, colleague):
                    leave.with_user(someone).action_back_to_approval()  # the core skips what it refuses
                    self.assertEqual(leave.state, "validate")
                    with self.assertRaises(UserError):
                        leave.with_user(someone).write({"state": "confirm"})
                    with self.assertRaises(UserError):
                        leave.with_user(someone).write({"request_date_to": date(2027, 4, 20)})

    def test_director_decides_a_sick_leave_already_started(self):
        today = fields.Date.today()
        leave = self._leave(
            self.sick,
            today - timedelta(days=3),
            today,
            user=self.admin_user,
            employee_id=self.admin_user.employee_id.id,
        )
        leave.with_user(self.director_user).with_context(his_refuse_reason="No certificate").action_refuse()
        self.assertEqual(leave.state, "refuse")
        self.assertEqual(leave.his_refuse_reason, "No certificate")

    def test_director_does_not_reach_other_leaves(self):
        leave = self._leave(self.sick, date(2027, 4, 5), date(2027, 4, 6))
        self.assertFalse(self.env["hr.leave"].with_user(self.director_user).search([("id", "=", leave.id)]))
        with self.assertRaises(UserError):
            leave.with_user(self.director_user).action_approve()
        leave.with_user(self.admin_user).action_approve()
        self.assertEqual(leave.state, "validate")

    def test_leave_is_not_created_already_approved(self):
        with self.assertRaises(UserError):
            self._leave(
                self.sick,
                date(2027, 4, 5),
                date(2027, 4, 6),
                user=self.admin_user,
                employee_id=self.admin_user.employee_id.id,
                state="validate",
            )
        approved = self._leave(self.sick, date(2027, 4, 7), date(2027, 4, 8), user=self.admin_user)
        approved.with_user(self.admin_user).action_approve()
        with self.assertRaises(UserError):
            approved.with_user(self.admin_user).write({"employee_id": self.admin_user.employee_id.id})

    def test_hr_user_does_not_edit_own_employee_record(self):
        own = self.payroll_user.employee_id.with_user(self.payroll_user)
        for vals in (
            {"leave_manager_id": self.payroll_user.id},
            {"parent_id": self.employee.id},
            {"resource_calendar_id": False},
        ):
            with self.subTest(vals), self.assertRaisesRegex(AccessError, "your own employee record"):
                own.write(vals)
        with self.assertRaisesRegex(AccessError, "your own employee record"):
            own.sudo().version_id.with_user(self.payroll_user).write({"resource_calendar_id": False})
        self.employee.with_user(self.payroll_user).write({"leave_manager_id": self.manager_user.id})
        # « Mon profil » reste ouvert a chacun
        self.payroll_user.with_user(self.payroll_user).write({"private_phone": "0550 11 22 33"})
        self.assertEqual(self.payroll_user.employee_id.private_phone, "0550 11 22 33")

    # ------------------------------------------------------------------
    # Relecture : les autres portes, et les gestes normaux qui restent
    # ------------------------------------------------------------------

    def test_context_keys_do_not_approve(self):
        own = self._leave(self.sick, date(2027, 4, 5), date(2027, 4, 6))
        keys = {"leave_fast_create": True, "leave_skip_state_check": True}
        with self.assertRaises(UserError):
            own.with_user(self.employee_user).with_context(**keys).write({"state": "validate"})
        hr_leave = self._hr_leave(self.admin_user)
        with self.assertRaises(UserError):
            hr_leave.with_user(self.admin_user).with_context(**keys).action_approve(False)
        visit = self.env["hr.leave.type"].search([("leave_validation_type", "=", "no_validation")], limit=1)
        with self.assertRaises(UserError), self.cr.savepoint():
            mine = hr_leave.with_user(self.admin_user).with_context(**keys)
            mine.write({"holiday_status_id": visit.id})
            mine.write({"holiday_status_id": self.sick.id, "state": "validate"})
        self.env.invalidate_all()
        self.assertEqual((own.state, hr_leave.state), ("confirm", "confirm"))

    def test_company_closure_leaves_hr_to_the_director(self):
        everyone = self.employee | self.teacher | self.admin_user.employee_id | self.head_user.employee_id
        wizard = (
            self.env["hr.leave.generate.multi.wizard"]
            .with_user(self.admin_user)
            .create(
                {
                    "name": "Closure",
                    "holiday_status_id": self.unpaid.id,
                    "allocation_mode": "employee",
                    "employee_ids": [(6, 0, everyone.ids)],
                    "date_from": date(2027, 8, 2),
                    "date_to": date(2027, 8, 3),
                }
            )
        )
        action = wizard.action_generate_time_off()
        leaves = self.env["hr.leave"].search(action["domain"])
        state = {leave.employee_id: leave.state for leave in leaves}
        self.assertEqual(len(leaves), 4)
        self.assertEqual((state[self.employee], state[self.teacher]), ("validate", "validate"))
        waiting = leaves.filtered(lambda lv: lv.state == "confirm")
        self.assertEqual(waiting.employee_id, (self.admin_user | self.head_user).employee_id)
        self.assertFalse(self.env["resource.calendar.leaves"].search([("holiday_id", "in", waiting.ids)]))

    def test_schedule_of_a_colleague_with_approved_leave(self):
        leave = self._hr_leave(self.head_user)
        leave.with_user(self.director_user).action_approve()
        other = self.env.company.resource_calendar_id.copy({"name": "Afternoon"})
        self.head_user.employee_id.with_user(self.admin_user).write({"resource_calendar_id": other.id})
        self.assertEqual(self.head_user.employee_id.resource_calendar_id, other)
        self.assertEqual(leave.state, "validate")

    def test_own_record_has_no_other_door(self):
        me, mine = self.payroll_user, self.payroll_user.employee_id
        calendar = self.env.company.resource_calendar_id
        colleague = self.employee.version_id
        day = fields.Date.today() + timedelta(days=40)
        doors = {
            "account on the resource": lambda: mine.resource_id.with_user(me).write({"user_id": False}),
            "new version": lambda: mine.with_user(me).create_version(
                {"date_version": day, "resource_calendar_id": calendar.id}
            ),
            "version by default": lambda: (
                self.env["hr.version"]
                .with_user(me)
                .with_context(default_employee_id=mine.id, default_date_version=day)
                .create([{}])
            ),
            "version of a colleague": lambda: colleague.with_user(me).write({"employee_id": mine.id}),
            "absence on the calendar": lambda: (
                self.env["resource.calendar.leaves"]
                .with_user(me)
                .create(
                    {
                        "name": "x",
                        "resource_id": mine.resource_id.id,
                        "calendar_id": calendar.id,
                        "date_from": datetime(2027, 4, 5, 8),
                        "date_to": datetime(2027, 4, 5, 17),
                    }
                )
            ),
            "archive by deletion": lambda: mine.with_user(me).unlink(),
        }
        for name, door in doors.items():
            with self.subTest(name), self.assertRaises(UserError), self.cr.savepoint():
                door()

    def test_account_of_an_employee_is_changed_by_an_administrator(self):
        emp = self.head_user.employee_id
        for record in (emp, emp.resource_id):
            with self.subTest(record._name), self.assertRaisesRegex(AccessError, "administrator changes"):
                record.with_user(self.admin_user).write({"user_id": False})
        spare = self.env["resource.resource"].create({"name": "Spare"})
        with self.assertRaisesRegex(AccessError, "administrator changes"):
            emp.with_user(self.admin_user).write({"resource_id": spare.id})
        self.teacher.with_user(self.admin_user).write({"user_id": self.director_user.id})  # une premiere liaison
        self.assertEqual(self.teacher.user_id, self.director_user)

    def test_closure_goes_on_when_hr_already_has_leave(self):
        held = self._leave(
            self.sick,
            date(2027, 8, 3),
            date(2027, 8, 3),
            user=self.head_user,
            employee_id=self.head_user.employee_id.id,
        )
        people = self.employee | self.head_user.employee_id | self.admin_user.employee_id
        wizard = (
            self.env["hr.leave.generate.multi.wizard"]
            .with_user(self.admin_user)
            .create(
                {
                    "name": "Closure",
                    "holiday_status_id": self.unpaid.id,
                    "allocation_mode": "employee",
                    "employee_ids": [(6, 0, people.ids)],
                    "date_from": date(2027, 8, 2),
                    "date_to": date(2027, 8, 4),
                }
            )
        )
        leaves = self.env["hr.leave"].search(wizard.action_generate_time_off()["domain"])
        self.assertEqual(leaves.employee_id, self.employee | self.admin_user.employee_id)
        self.assertEqual(held.state, "confirm")
        waiting = leaves.filtered(lambda lv: lv.state == "confirm")
        self.assertEqual(waiting.sudo().activity_ids.user_id, self.env.company._his_hr_user("director"))

    def test_administrator_creates_own_employee_record(self):
        admin = self.env["res.users"].create(
            {
                "name": "Access Admin",
                "login": "access.admin@his.test",
                "group_ids": [(6, 0, [self.env.ref("base.group_system").id, self.env.ref("hr.group_hr_manager").id])],
            }
        )
        admin.with_user(admin).action_create_employee()
        self.assertTrue(admin.employee_id)
        with self.assertRaises(AccessError):
            admin.employee_id.with_user(admin).job_title = "Director"

    def test_director_decides_a_leave_of_two_approvals(self):
        double = self.env.ref("his_hr_leave.leave_type_unpaid")
        self.assertEqual(double.leave_validation_type, "both")
        leave = self._hr_leave(self.admin_user, double)
        leave.with_user(self.admin_user).name = "Family matter"
        as_director = leave.with_user(self.director_user)
        self.assertEqual(as_director.name, "Family matter")  # who decides reads the reason
        as_director.action_approve()
        self.assertEqual((leave.state, leave.second_approver_id), ("validate", self.director_user.employee_id))
