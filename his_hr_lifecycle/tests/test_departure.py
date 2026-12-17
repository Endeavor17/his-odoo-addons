import base64
from datetime import timedelta

from odoo import fields
from odoo.addons.his_hr_dossier.tests.common import HisHrCase
from odoo.exceptions import AccessError, UserError, ValidationError


class TestDeparture(HisHrCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.today()
        cls.Departure = cls.env["his.hr.departure"]
        product = cls.env["product.product"].create({"name": "Laptop", "is_storable": True, "tracking": "serial"})
        Lot = cls.env["stock.lot"]
        cls.lots = Lot.create(
            [
                {"name": "SN-001", "product_id": product.id, "his_holder_employee_id": cls.employee.id},
                {"name": "SN-002", "product_id": product.id, "his_holder_employee_id": cls.employee.id},
            ]
        )
        cls.hr_officer = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Olivia Officer",
                    "login": "officer.dep@his.test",
                    "group_ids": [(6, 0, [cls.env.ref("hr.group_hr_user").id])],
                }
            )
        )

    def _new(self, employee=None, **vals):
        return self.Departure.create(
            dict(
                {
                    "employee_id": (employee or self.employee).id,
                    "reason": "resignation",
                    "resignation_received_on": self.today,
                    "notice_days": 30,
                    "effective_date": self.today + timedelta(days=30),
                },
                **vals,
            )
        )

    def _registered(self, employee=None, **vals):
        departure = self._new(employee, **vals)
        departure.with_user(self.admin_user).action_register()
        return departure

    def _user_for(self, employee, login):
        user = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {"name": employee.name, "login": login, "group_ids": [(6, 0, [self.env.ref("base.group_user").id])]}
            )
        )
        employee.user_id = user
        return user

    def _admin_reminders(self, departure):
        return departure.activity_ids.filtered(
            lambda a: a.user_id == self.admin_user and a.summary and "not returned" in a.summary
        )

    def test_resignation_needs_receipt_date(self):
        with self.assertRaises(UserError):
            self._new(resignation_received_on=False)

    def test_register_builds_lines_from_held_assets(self):
        departure = self._registered()
        self.assertEqual(departure.state, "in_progress")
        assets = departure.line_ids.filtered(lambda line: line.kind == "asset")
        self.assertEqual(assets.lot_id, self.lots)
        self.assertEqual(len(departure.line_ids.filtered(lambda line: line.kind == "access")), 5)
        self.assertEqual(len(departure.line_ids.filtered(lambda line: line.kind == "handover")), 1)

    def test_register_sends_notice_and_tasks(self):
        departure = self._registered()
        self.assertTrue(departure.notice_ack_id)
        self.assertEqual(departure.notice_ack_id.employee_id, self.employee)
        users = departure.activity_ids.user_id
        for user in (self.manager_user, self.it_user, self.payroll_user):
            self.assertIn(user, users)
        self.assertTrue(departure.exit_input_id)

    def test_employee_without_manager_clearance_goes_to_head(self):
        self.employee.parent_id = False
        departure = self._registered()
        self.assertIn(self.head_user, departure.activity_ids.user_id)

    def test_clearance_needs_all_assets_back(self):
        departure = self._registered()
        as_manager = departure.with_user(self.manager_user)
        with self.assertRaises(UserError):
            as_manager.action_validate_clearance()
        departure.line_ids.filtered(lambda line: line.kind == "asset").with_user(self.manager_user).write(
            {"done": True}
        )
        as_manager.action_validate_clearance()
        self.assertEqual(departure.clearance_validated_by_id, self.manager_user)
        self.assertFalse(self.lots.his_holder_employee_id)

    def test_tasks_follow_the_effective_date(self):
        departure = self._registered()
        departure.with_user(self.admin_user).effective_date = self.today + timedelta(days=5)
        self.assertEqual(set(departure.activity_ids.mapped("date_deadline")), {self.today + timedelta(days=5)})

    def test_manager_writes_only_handover(self):
        departure = self._registered()
        departure.with_user(self.manager_user).write({"handover_note": "<p>Files moved</p>"})
        with self.assertRaises(AccessError):
            departure.with_user(self.manager_user).write({"effective_date": self.today})

    def test_manager_ticks_the_checklist_from_the_form(self):
        departure = self._registered()
        asset = departure.line_ids.filtered(lambda line: line.kind == "asset")[:1]
        departure.with_user(self.manager_user).write({"line_ids": [(1, asset.id, {"done": True})]})
        self.assertTrue(asset.done)
        self.assertEqual(asset.done_by_id, self.manager_user)
        with self.assertRaises(AccessError):
            departure.with_user(self.manager_user).write({"line_ids": [(1, asset.id, {"name": "Renamed"})]})

    def test_it_ticks_access_lines_only(self):
        departure = self._registered()
        access = departure.line_ids.filtered(lambda line: line.access == "badge")
        departure.with_user(self.it_user).write({"line_ids": [(1, access.id, {"done": True})]})
        self.assertTrue(access.done)
        asset = departure.line_ids.filtered(lambda line: line.kind == "asset")[:1]
        with self.assertRaises(AccessError):
            departure.with_user(self.it_user).write({"line_ids": [(1, asset.id, {"done": True})]})
        with self.assertRaises(AccessError):
            departure.with_user(self.it_user).write({"handover_note": "<p>No</p>"})

    def test_access_lines_have_a_stable_key(self):
        departure = self._registered()
        access = departure.line_ids.filtered(lambda line: line.kind == "access")
        self.assertEqual(set(access.mapped("access")), {"odoo", "email", "badge", "directory", "chats"})

    def test_one_departure_under_way_per_employee(self):
        departure = self._registered()
        with self.assertRaises(ValidationError):
            self._new()
        departure.with_user(self.admin_user).action_cancel()
        self.assertFalse(departure.activity_ids)
        self._new()

    def test_effective_runs_native_departure(self):
        user = self._user_for(self.employee, "sara.user@his.test")
        departure = self._registered(effective_date=self.today)
        self.Departure._cron_departures(self.today)
        self.assertEqual(departure.state, "effective")
        self.assertFalse(self.employee.active)
        self.assertEqual(self.employee.departure_date, self.today)
        self.assertEqual(self.employee.departure_reason_id, departure.departure_reason_id)
        self.assertFalse(user.active)
        self.assertTrue(departure.line_ids.filtered(lambda line: line.access == "odoo").done)
        self.assertTrue(departure.certificate_ack_id and departure.settlement_ack_id)
        cnas_exit = self.env["his.hr.deadline"].search(
            [("res_model", "=", departure._name), ("res_id", "=", departure.id), ("kind", "=", "cnas_exit")]
        )
        self.assertEqual(cnas_exit.date, self.today + timedelta(days=10))
        self.assertEqual(cnas_exit.state, "open")

    def test_effective_without_user(self):
        departure = self._registered(effective_date=self.today)
        self.Departure._cron_departures(self.today)
        self.assertEqual(departure.state, "effective")

    def test_asset_reminder_period(self):
        departure = self._registered(effective_date=self.today)
        self.Departure._cron_departures(self.today)
        self.assertEqual(len(self._admin_reminders(departure)), 1)
        self.Departure._cron_departures(self.today + timedelta(days=1))
        self.assertEqual(len(self._admin_reminders(departure)), 1)
        self.Departure._cron_departures(self.today + timedelta(days=3))
        self.assertEqual(len(self._admin_reminders(departure)), 2)

    def test_close_needs_documents_and_cnas_exit(self):
        departure = self._registered(effective_date=self.today)
        self.Departure._cron_departures(self.today)
        with self.assertRaises(UserError):
            departure.action_close()
        departure.line_ids.write({"done": True})
        departure.action_validate_clearance()
        for ack in departure.certificate_ack_id | departure.settlement_ack_id:
            ack.paper_scan = base64.b64encode(b"%PDF scan")
            ack.action_mark_paper()
        with self.assertRaises(UserError):
            departure.action_close()
        with self.assertRaises(AccessError):
            departure.with_user(self.manager_user).action_cnas_exit_declared()
        departure.with_user(self.payroll_user).action_cnas_exit_declared()
        self.assertTrue(departure.cnas_exit_done)
        departure.action_close()
        self.assertFalse(departure.activity_ids)
        self.assertEqual(departure.state, "closed")

    def test_certificate_without_job_title_reads_cleanly(self):
        departure = self._registered(effective_date=self.today)
        self.Departure._cron_departures(self.today)
        html = (
            self.env["ir.actions.report"]
            ._render_qweb_html("his_hr_lifecycle.report_departure_work_certificate", departure.ids)[0]
            .decode()
        )
        self.assertNotIn(" as .", " ".join(html.split()))

    def test_review_end_opens_departure(self):
        self.employee.version_id.sudo().contract_date_end = self.today + timedelta(days=20)
        self.env["his.hr.deadline"]._cron_process(self.today)
        review = self.env["his.hr.contract.review"].search([("employee_id", "=", self.employee.id)])
        review.decision = "end"
        review.with_user(self.head_user).action_decide()
        self.assertTrue(review.departure_id)
        self.assertEqual(review.departure_id.reason, "contract_end")
        self.assertEqual(review.departure_id.effective_date, review.due_date)
        review.departure_id.with_user(self.admin_user).action_register()
        self.assertEqual(review.departure_id.notice_ack_id, review.ack_id)

    def test_teacher_departure_touches_no_campus_model(self):
        models = [
            m
            for m in self.env.registry
            if m.startswith(("campus.", "insite.")) and not self.env[m]._abstract and not self.env[m]._transient
        ]
        before = {m: self.env[m].sudo().with_context(active_test=False).search([]).mapped("write_date") for m in models}
        departure = self._registered(self.teacher, effective_date=self.today)
        self.Departure._cron_departures(self.today)
        self.assertEqual(departure.state, "effective")
        after = {m: self.env[m].sudo().with_context(active_test=False).search([]).mapped("write_date") for m in models}
        self.assertEqual(before, after)

    def test_clearance_needs_a_registered_departure(self):
        departure = self._new()
        with self.assertRaises(UserError):
            departure.with_user(self.manager_user).action_validate_clearance()

    def test_cancel_cancels_the_departure_letters(self):
        departure = self._registered()
        departure.with_user(self.admin_user).action_cancel()
        self.assertEqual(departure.notice_ack_id.state, "cancelled")

    def test_exit_answers_hidden_from_talent(self):
        talent = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Tina Talent",
                    "login": "talent.dep@his.test",
                    "group_ids": [(6, 0, [self.env.ref("his_hr_dossier.group_hr_talent").id])],
                }
            )
        )
        departure = self._registered()
        answer = departure.sudo().exit_input_id
        self.assertFalse(self.env["survey.user_input"].with_user(talent).search([("id", "=", answer.id)]))
        self.assertTrue(self.env["survey.user_input"].with_user(self.head_user).search([("id", "=", answer.id)]))

    def test_cnas_file_needs_hr_administration(self):
        with self.assertRaises(AccessError):
            self.employee.with_user(self.manager_user).action_his_open_cnas_reduction()

    def test_exit_answers_hidden_from_hr_officer(self):
        departure = self._registered()
        with self.assertRaises(AccessError):
            departure.with_user(self.hr_officer).read(["exit_input_id"])
        departure.with_user(self.hr_officer).read(["exit_reason_id"])

    def test_hr_admin_who_manages_a_team_sees_all_departures(self):
        dep = self._new(employee=self.env["hr.employee"].create({"name": "Outside Team"}))
        self.admin_user.group_ids = [(4, self.env.ref("his_hr_dossier.group_hr_team_manager").id)]
        self.assertIn(dep, self.Departure.with_user(self.admin_user).search([]))

    def test_departure_tasks_in_assignee_language(self):
        self.env["res.lang"]._activate_lang("fr_FR")
        self.env["ir.module.module"]._load_module_terms(["his_hr_lifecycle"], ["fr_FR"])
        self.it_user.lang = "fr_FR"
        dep = self._registered()
        acts = dep.sudo().activity_ids
        self.assertEqual(
            acts.filtered(lambda a: a.user_id == self.it_user).summary, "Révoquer les accès à la date effective"
        )
        self.assertEqual(
            acts.filtered(lambda a: a.user_id == self.payroll_user).summary, "Prepare the final settlement"
        )

    def test_departure_moves_by_its_buttons_only(self):
        Departure = self.Departure.with_user(self.admin_user)
        vals = {"employee_id": self.employee.id, "reason": "other", "effective_date": self.today}
        for extra in ({"state": "effective"}, {"clearance_validated_on": self.today}):
            with self.subTest(extra), self.assertRaisesRegex(AccessError, "through its buttons"), self.cr.savepoint():
                Departure.create({**vals, **extra})
        dep = Departure.create(vals)
        for extra in ({"state": "closed"}, {"clearance_validated_by_id": self.admin_user.id}):
            with self.subTest(extra), self.assertRaisesRegex(AccessError, "through its buttons"):
                dep.write(extra)
        self.assertTrue(self.employee.active)
        with self.assertRaises(AccessError):
            dep.with_user(self.payroll_user).action_cancel()
        dep.action_cancel()
        self.assertEqual(dep.state, "cancelled")

    def test_registered_departure_stays(self):
        dep = self._registered().with_user(self.admin_user)
        with self.assertRaisesRegex(AccessError, "through its buttons"):
            dep.write({"employee_id": self.teacher.id})
        with self.assertRaisesRegex(UserError, "Cancel a departure"):
            dep.unlink()

    def test_exit_interview_link_stays_out_of_the_departure(self):
        departure = self._registered(effective_date=self.today)
        mail = self.env["mail.mail"].search(
            [("email_to", "=", "sara@perso.test"), ("body_html", "like", "/survey/start/")]
        )
        self.assertEqual(len(mail), 1)
        self.assertFalse(mail.model)
        self.assertIn(self.admin_user.email, mail.reply_to)
        self.assertFalse(departure.sudo().message_ids.filtered(lambda m: "/survey/start/" in (m.body or "")))

    def test_only_hr_administration_closes(self):
        departure = self._registered(effective_date=self.today)
        with self.assertRaisesRegex(AccessError, "Only HR Administration"):
            departure.with_user(self.it_user).action_close()

    def test_letters_print_for_hr_only(self):
        departure = self._registered(effective_date=self.today)
        Report = self.env["ir.actions.report"]
        certificate = "his_hr_lifecycle.report_departure_work_certificate"
        for user in (self.it_user, self.manager_user):
            with self.assertRaisesRegex(AccessError, "not allowed to print"):
                Report.with_user(user)._render_qweb_html(certificate, departure.ids)
        Report.with_user(self.admin_user)._render_qweb_html(certificate, departure.ids)
        for xmlid in (
            "report_departure_resignation_reply",
            "report_departure_end_notice",
            "report_departure_work_certificate",
            "report_departure_settlement_receipt",
            "report_contract_confirmation",
            "report_contract_amendment",
            "report_contract_end_notice",
        ):
            self.assertTrue(self.env.ref("his_hr_lifecycle." + xmlid).group_ids, xmlid)
