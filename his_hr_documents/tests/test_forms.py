import base64
import io
import zipfile
from datetime import date

from odoo.addons.his_hr_leave.tests.common import HisLeaveCase
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import freeze_time
from odoo.tools.safe_eval import safe_eval

# Tuesday 9 March 2027, 10:00 in Algiers.
NOW = "2027-03-09 09:00:00"
D = "his_hr_documents.report_%s"
NEW_REPORTS = (
    "leave_request",
    "recovery_request",
    "work_certificate",
    "leave_exit_annual",
    "leave_exit_other",
    "departure_clearance",
    "overtime_request",
    "employment_contract",
)


@tagged("post_install", "-at_install")
class TestForms(HisLeaveCase):
    """PR 3 (spec 2, 9.8-9.10): HR's forms D1, D2, D4, D7-D11."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.startClassPatcher(freeze_time(NOW))
        ref = cls.env.ref
        cls.company = cls.env.company
        cls.company.write({"his_hr_director_user_id": cls.director_user.id})
        if not cls.company.his_doc_code:
            cls.company.his_doc_code = "HIS"
        calendar = cls.company.resource_calendar_id
        calendar.tz = "Africa/Algiers"
        for emp in (cls.employee, cls.manager_emp):
            emp.write({"tz": "Africa/Algiers", "resource_calendar_id": calendar.id})
        employee_group = ref("his_hr_leave.group_hr_employee")
        cls.employee_user.group_ids = [(4, employee_group.id)]
        cls.annual = ref("his_hr_leave.leave_type_annual")
        cls.unpaid = ref("his_hr_leave.leave_type_unpaid")
        cls.exceptional = ref("his_hr_leave.leave_type_exceptional")
        cls.sick = ref("his_hr_leave.leave_type_sick")
        cls.recovery = ref("his_hr_time.leave_type_recovery")
        Allocation = cls.env["hr.leave.allocation"]
        for leave_type, days in ((cls.annual, 30), (cls.recovery, 2)):
            Allocation.create(
                {
                    "employee_id": cls.employee.id,
                    "holiday_status_id": leave_type.id,
                    "number_of_days": days,
                    "date_from": date(2027, 1, 1),
                    "date_to": date(2027, 12, 31),
                }
            ).action_approve()
        # A colleague outside the manager's team, with an account of her own.
        cls.colleague_user = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Nadia Collegue",
                    "login": "nadia.colleague@his.test",
                    "group_ids": [(6, 0, [ref("base.group_user").id, employee_group.id])],
                }
            )
        )
        cls.colleague = cls.env["hr.employee"].create(
            {"name": "Nadia Collegue", "user_id": cls.colleague_user.id, "tz": "Africa/Algiers"}
        )

    def _leave(self, leave_type, start, end, user=None, employee=None, **kw):
        vals = {
            "employee_id": (employee or self.employee).id,
            "holiday_status_id": leave_type.id,
            "request_date_from": start,
            "request_date_to": end,
        }
        vals.update(kw)
        return self.env["hr.leave"].with_user(user or self.employee_user).create(vals)

    def _next_number(self, company=None):
        return (company or self.company)._his_doc_next_ref(date(2027, 3, 9))

    def _pdf(self, data):
        self.assertTrue(data.startswith(b"%PDF"))

    # --- D7 / D8: the exit authorisation is the leave certificate of these types -------------------

    def test_d7_at_annual_validation_numbered_once(self):
        leave = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 8))
        self.assertEqual(leave._his_certificate_report(), self.env.ref(D % "leave_exit_annual"))
        self.assertFalse(leave.sudo().his_doc_ref, "no number before the decision")
        leave.with_user(self.manager_user).action_approve()
        self.assertEqual(leave.state, "validate")
        self.assertEqual(leave.sudo().his_doc_ref, "N° 0001/RH/HIS/2027")
        doc = leave.sudo().his_certificate_document_id
        self.assertEqual(doc.type_id, self.env.ref("his_hr_leave.doc_type_leave_certificate"))
        self._pdf(base64.b64decode(doc.file))
        doc.with_user(self.employee_user).read(["file_name"])  # in My Documents
        mails = self.env["mail.mail"].sudo().search([("model", "=", "hr.leave"), ("res_id", "=", leave.id)])
        self.assertTrue(mails.filtered("attachment_ids"), "emailed to the employee as before")
        # re-validated: same document, same number
        leave.sudo().action_back_to_approval()
        leave.with_user(self.manager_user).action_approve()
        self.assertEqual(leave.sudo().his_doc_ref, "N° 0001/RH/HIS/2027")
        self.assertEqual(leave.sudo().his_certificate_document_id, doc)
        self.assertEqual(self._next_number(), "N° 0002/RH/HIS/2027")

    def test_d7_labels(self):
        leave = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 8))
        leave.with_user(self.manager_user).action_approve()
        leave = leave.sudo()
        self.assertIn("0001/RH/HIS/2027", leave.his_doc_ref_ar)
        self.assertNotIn("N°", leave.his_doc_ref_ar)
        self.assertIn("2027", leave.his_doc_year)
        self.assertIn("04/04/2027", leave.his_doc_date)
        self.assertIn("08/04/2027", leave.his_doc_end)
        self.assertIn("5", leave.his_doc_days)
        resume = leave._his_doc_resume_day()
        self.assertGreater(resume, date(2027, 4, 8))
        self.assertTrue(self.company.resource_calendar_id._works_on_date(resume))
        self.assertIn(resume.strftime("%d/%m/%Y"), leave.his_doc_resume)
        self.assertIn("09/03/2027", leave.his_doc_decided)
        self.assertEqual(leave.his_doc_signatory, self.director_user.name)
        self.assertEqual(leave.his_doc_worker_term, "العامل")

    def test_d8_for_unpaid_and_exceptional(self):
        unpaid = self._leave(self.unpaid, date(2027, 4, 11), date(2027, 4, 12))
        self.assertEqual(unpaid._his_certificate_report(), self.env.ref(D % "leave_exit_other"))
        unpaid.with_user(self.manager_user).action_approve()
        self.assertFalse(unpaid.sudo().his_doc_ref, "numbered at the final decision only")
        unpaid.with_user(self.admin_user).action_approve()
        self.assertEqual(unpaid.sudo().his_doc_ref, "N° 0001/RH/HIS/2027")
        self.assertEqual((unpaid.his_doc_unpaid_box, unpaid.his_doc_exceptional_box), ("☒", "☐"))
        exceptional = self._leave(self.exceptional, date(2027, 4, 18), date(2027, 4, 19), user=self.admin_user)
        self.assertEqual((exceptional.his_doc_unpaid_box, exceptional.his_doc_exceptional_box), ("☐", "☒"))
        self.assertEqual(exceptional.his_doc_annual_box, "☐")

    def test_other_types_keep_the_qweb_certificate(self):
        report = self.env.ref("his_hr_leave.action_report_leave_certificate")
        self.assertFalse(report.binding_model_id, "no longer in the Print menu")
        other = self.env["hr.leave.type"].create(
            {"name": "Paternity (forms test)", "requires_allocation": False, "leave_validation_type": "manager"}
        )
        leave = self._leave(other, date(2027, 5, 2), date(2027, 5, 4), user=self.admin_user)
        self.assertEqual(leave._his_certificate_report(), "his_hr_leave.action_report_leave_certificate")
        leave.with_user(self.manager_user).action_approve()
        self.assertEqual(leave.state, "validate")
        self.assertTrue(leave.sudo().his_certificate_document_id.file)
        self.assertFalse(leave.sudo().his_doc_ref)
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027")

    def test_htc_employee_prints_in_the_htc_register(self):
        htc = self.env["res.company"].create({"name": "HIS Training Center (forms)", "his_doc_code": "HTC"})
        self.colleague.sudo().company_id = htc
        self.manager_user.company_ids = [(4, htc.id)]
        self.admin_user.company_ids = [(4, htc.id)]
        leave = (
            self.env["hr.leave"]
            .sudo()
            .with_company(htc)
            .create(
                {
                    "employee_id": self.colleague.id,
                    "holiday_status_id": self.unpaid.id,
                    "request_date_from": date(2027, 4, 11),
                    "request_date_to": date(2027, 4, 12),
                }
            )
        )
        leave._action_validate(check_state=False)
        self.assertEqual(leave.his_doc_ref, "N° 0001/RH/HTC/2027")
        self.assertEqual(leave.his_doc_worker_term, "الموظف")
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027", "the HIS register is untouched")

    # --- D1 / D2: the paper request forms ------------------------------------------------------

    def test_print_the_form_picks_d1_or_d2(self):
        annual = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 8))
        action = annual.with_user(self.employee_user).action_his_print_form()
        self.assertEqual(action["report_name"], self.env.ref(D % "leave_request").report_name)
        recovery = self.env["hr.leave"].create(
            {
                "employee_id": self.employee.id,
                "holiday_status_id": self.recovery.id,
                "request_date_from": date(2027, 3, 22),
                "request_date_to": date(2027, 3, 22),
            }
        )
        action = recovery.with_user(self.employee_user).action_his_print_form()
        self.assertEqual(action["report_name"], self.env.ref(D % "recovery_request").report_name)
        sick = self._leave(self.sick, date(2027, 5, 2), date(2027, 5, 4), user=self.admin_user)
        self.assertFalse(sick.his_doc_request_report_id)
        with self.assertRaises(UserError):
            sick.action_his_print_form()
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027", "D1 and D2 take no number")

    def test_d1_labels(self):
        self.employee.sudo().private_phone = "0550 12 34 56"
        leave = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 8))
        self.assertEqual((leave.his_doc_annual_box, leave.his_doc_unpaid_box), ("☒", "☐"))
        self.assertIn("0550 12 34 56", leave.sudo().his_doc_phone)
        self.assertIn(self.manager_emp.name, leave.his_doc_manager)
        self.assertEqual(leave.his_doc_accepted_box, "☐")
        # the balance box of HR: 30 days, 5 asked, 25 left
        self.assertIn("30", leave.his_doc_balance)
        self.assertIn("5", leave.his_doc_taken)
        self.assertIn("25", leave.his_doc_left)
        unpaid = self._leave(
            self.unpaid, date(2027, 4, 11), date(2027, 4, 12), user=self.admin_user, private_name="Family matter"
        )
        self.assertIn("Family matter", unpaid.sudo().his_doc_reason)
        self.assertFalse(unpaid.his_doc_balance, "no balance without allocation")

    def test_request_forms_print_rights(self):
        mine = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 8))
        theirs = self._leave(
            self.unpaid, date(2027, 4, 11), date(2027, 4, 12), user=self.admin_user, employee=self.colleague
        )
        Report = self.env["ir.actions.report"]

        def render(user, name, leave):
            # as the print route: sudo, the real user checked
            return Report.with_user(user).sudo()._render_py3o(D % name, leave.ids)[0]

        self._pdf(render(self.employee_user, "leave_request", mine))
        self._pdf(render(self.manager_user, "leave_request", mine))
        self._pdf(render(self.admin_user, "leave_request", theirs))
        for user in (self.employee_user, self.manager_user):
            with self.assertRaises(AccessError):
                render(user, "leave_request", theirs)
        with self.assertRaises(AccessError):
            render(self.employee_user, "leave_exit_annual", mine)

    # --- D10: overtime authorisation request ---------------------------------------------------

    def _overtime(self, employee=None):
        return (
            self.env["his.hr.overtime.request"]
            .with_user(self.manager_user)
            .create(
                {
                    "employee_id": (employee or self.employee).id,
                    "date": date(2027, 3, 15),
                    "time_start": 17.0,
                    "hours": 2,
                    "kind": "planned",
                    "reason_id": self.env.ref("his_hr_time.overtime_reason_exams").id,
                    "reason": "Exam papers to prepare",
                }
            )
        )

    def test_d10_print_and_rights(self):
        request = self._overtime()
        self.assertIn("17:00", request.his_doc_from)
        self.assertIn("19:00", request.his_doc_to)
        self.assertIn("Exam papers", request.his_doc_tasks)
        self.assertIn(self.manager_emp.name, request.his_doc_manager)
        action = request.with_user(self.manager_user).action_his_print_form()
        self.assertEqual(action["report_name"], self.env.ref(D % "overtime_request").report_name)
        Report = self.env["ir.actions.report"]
        for user in (self.employee_user, self.manager_user, self.admin_user):
            self._pdf(Report.with_user(user)._render_py3o(D % "overtime_request", request.ids)[0])
        with self.assertRaises(AccessError):
            Report.with_user(self.colleague_user)._render_py3o(D % "overtime_request", request.ids)

    # --- D9 / D4: the departure --------------------------------------------------------------------

    def _departure(self, effective=date(2027, 4, 8)):
        departure = self.env["his.hr.departure"].create(
            {
                "employee_id": self.employee.id,
                "reason": "resignation",
                "resignation_received_on": date(2027, 3, 9),
                "notice_days": 30,
                "effective_date": effective,
            }
        )
        departure.with_user(self.admin_user).action_register()
        return departure

    def test_d9_numbered_at_registration(self):
        draft = self.env["his.hr.departure"].create(
            {"employee_id": self.employee.id, "reason": "other", "effective_date": date(2027, 4, 8)}
        )
        self.assertFalse(draft.his_clearance_ref)
        draft.with_user(self.admin_user).action_cancel()
        departure = self._departure()
        self.assertEqual(departure.his_clearance_ref, "N° 0001/RH/HIS/2027")
        self.assertEqual(departure.his_clearance_date, date(2027, 3, 9))
        self.assertIn("08/04/2027", departure.his_doc_exit_date)
        action = departure.with_user(self.admin_user).action_his_print_clearance()
        self.assertEqual(action["report_name"], self.env.ref(D % "departure_clearance").report_name)
        Report = self.env["ir.actions.report"]
        self._pdf(Report.with_user(self.admin_user)._render_py3o(D % "departure_clearance", departure.ids)[0])
        with self.assertRaises(AccessError):
            Report.with_user(self.manager_user)._render_py3o(D % "departure_clearance", departure.ids)
        self.assertEqual(departure.his_clearance_ref, "N° 0001/RH/HIS/2027", "a reprint takes no number")
        self.assertEqual(self._next_number(), "N° 0002/RH/HIS/2027")

    def test_d4_at_effective_handed_over_without_link(self):
        self.employee.sudo().write({"birthday": date(1990, 5, 4), "place_of_birth": "Blida", "ssnid": "9005041"})
        departure = self._departure()
        links = [("body_html", "like", "/his/hr/ack/")]
        before = self.env["mail.mail"].sudo().search_count(links)
        self.env["his.hr.departure"]._cron_departures(date(2027, 4, 8))
        self.assertEqual(departure.state, "effective")
        self.assertEqual(departure.his_certificate_ref, "N° 0002/RH/HIS/2027")
        ack = departure.sudo().certificate_ack_id
        self.assertFalse(ack.token, "no signing link")
        self._pdf(base64.b64decode(ack.document))
        # one link only: the final settlement receipt (QWeb, signed online as before)
        self.assertEqual(self.env["mail.mail"].sudo().search_count(links), before + 1)
        self.assertTrue(departure.sudo().settlement_ack_id.token)
        cert_type = self.env.ref("his_hr_documents.doc_type_work_certificate")
        doc = (
            self.env["his.hr.document"]
            .sudo()
            .search([("employee_id", "=", self.employee.id), ("type_id", "=", cert_type.id)])
        )
        self.assertEqual(len(doc), 1)
        self.assertEqual(doc.type_id.confidentiality, "hr_restricted")
        self.assertTrue(doc.type_id.employee_visible)
        self.assertFalse(
            self.env["his.hr.document"].with_user(self.manager_user).search([("id", "=", doc.id)]),
            "the manager does not read it",
        )
        departure = departure.sudo()
        self.assertEqual(departure.his_doc_birth_date, "04/05/1990")
        self.assertEqual(departure.his_doc_end_date, "08/04/2027")
        self.assertEqual(departure.his_doc_job, self.staff_job.name)
        # the paper scan closes it as before
        ack.paper_scan = base64.b64encode(b"%PDF scan")
        ack.action_mark_paper()
        self.assertTrue(ack.is_done)

    def test_d4_print_rights_and_system_print(self):
        departure = self._departure()
        Report = self.env["ir.actions.report"]
        with self.assertRaises(AccessError):
            Report.with_user(self.manager_user)._render_py3o(D % "work_certificate", departure.ids)
        # a business action of somebody without the print right still prints, as the system
        ack = (
            self.env["his.hr.acknowledgement"]
            .with_user(self.manager_user)
            ._his_request(departure, "Certificate", D % "work_certificate", self.employee, send_link=False)
        )
        self._pdf(base64.b64decode(ack.sudo().document))
        # the QWeb path is unchanged
        qweb = self.env["his.hr.acknowledgement"]._his_request(
            departure, "Notice", "his_hr_lifecycle.report_departure_end_notice", self.employee
        )
        self.assertTrue(qweb.sudo().document)  # QWeb prints HTML in tests (no wkhtmltopdf)
        self.assertTrue(qweb.sudo().token)

    # --- D11: the contract ---------------------------------------------------------------------

    def test_d11_sent_with_the_link(self):
        hiring = self._hiring(company_id=self.company.id)
        self.assertEqual(hiring._his_contract_report(), D % "employment_contract")
        ack = self._send(hiring)
        self._pdf(base64.b64decode(ack.document))
        self.assertTrue(ack.token, "the hire signs online as before")
        hiring = hiring.sudo()
        self.assertIn(hiring.name, hiring.his_doc_hire_name)
        self.assertIn(self.job.name, hiring.his_doc_hire_job)
        self.assertEqual(hiring.his_doc_signatory, self.director_user.name)
        self.assertIn("/", hiring.his_doc_academic_year)
        self.company.his_hr_director_user_id = False
        hiring.invalidate_recordset()
        self.assertEqual(hiring.his_doc_signatory, "", "never guessed")
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027", "the contract takes no number")

    # --- All the new templates ------------------------------------------------------------------

    def test_templates_render_and_are_listed(self):
        leave = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 8))
        departure = self._departure()
        hiring = self._hiring()
        records = {
            "leave_request": leave,
            "recovery_request": leave,
            "leave_exit_annual": leave,
            "leave_exit_other": leave,
            "work_certificate": departure,
            "departure_clearance": departure,
            "overtime_request": self._overtime(),
            "employment_contract": hiring,
        }
        Report = self.env["ir.actions.report"]
        templates = self.env.ref("his_hr_documents.action_his_hr_document_templates")
        shown = Report.with_user(self.admin_user).search(safe_eval(templates.domain))
        for name in NEW_REPORTS:
            with self.subTest(name):
                report = self.env.ref(D % name)
                self.assertEqual(report.report_type, "py3o")
                self.assertTrue(report.his_company_letterhead)
                self.assertTrue(report.group_ids)
                self.assertIn(report, shown)
                self._pdf(Report._render_py3o(report, records[name].ids)[0])
        self.assertEqual(self._next_number(), "N° 0002/RH/HIS/2027", "only the registration took a number")
        for xmlid in (
            "his_hr_lifecycle.report_departure_work_certificate",
            "his_hr_lifecycle.report_employment_contract",
            "his_hr_leave.action_report_leave_certificate",
        ):
            self.assertNotEqual(self.env.ref(xmlid).report_type, "py3o", "the QWeb drafts stay")

    # --- Review fixes ------------------------------------------------------------------------------

    def _odt_text(self, user, name, record):
        """What the document prints, rendered like the print route does (sudo, the real user checked)."""
        Report = self.env["ir.actions.report"].with_user(user).sudo()
        odt = Report._his_render_py3o_as(D % name, record.ids, "odt")
        with zipfile.ZipFile(io.BytesIO(odt)) as odf:
            return odf.read("content.xml").decode()

    def test_personal_labels_hidden_from_other_readers(self):
        self.employee.sudo().write(
            {
                "birthday": date(1990, 5, 4),
                "place_of_birth": "Blida",
                "ssnid": "9005041",
                "private_street": "12 rue des Oliviers",
                "private_phone": "0550 12 34 56",
            }
        )
        departure = self._departure()
        personal = ["his_doc_ssnid", "his_doc_birth_date", "his_doc_birth_place", "his_doc_home"]
        for user in (self.it_user, self.manager_user, self.payroll_user):
            with self.subTest(user=user.name):
                departure.with_user(user).read(["state"])  # the departure itself stays readable
                for field in personal:
                    with self.assertRaises(AccessError):
                        departure.with_user(user).read([field])
        departure.with_user(self.admin_user).read(personal)
        text = self._odt_text(self.admin_user, "work_certificate", departure)
        for value in ("9005041", "04/05/1990", "Blida", "12 rue des Oliviers"):
            self.assertIn(value, text)
        hiring = self._hiring()
        hiring.with_user(self.payroll_user).read(["name"])
        with self.assertRaises(AccessError):
            hiring.with_user(self.payroll_user).read(["his_doc_hire_nin"])
        leave = self._leave(self.annual, date(2027, 4, 4), date(2027, 4, 8))
        leave.with_user(self.manager_user).read(["state"])
        with self.assertRaises(AccessError):
            leave.with_user(self.manager_user).read(["his_doc_phone"])
        fields = leave._fields
        self.assertEqual(fields["his_doc_reason"].groups, fields["private_name"].groups, "as the private description")
        # the manager's D1 still prints the private phone (the print route reads as the system)
        self.assertIn("0550 12 34 56", self._odt_text(self.manager_user, "leave_request", leave))
        self.assertIn("0550 12 34 56", self._odt_text(self.employee_user, "leave_request", leave))

    def test_no_document_code_never_blocks_leaves_and_departures(self):
        nocode = self.env["res.company"].create({"name": "No Code Company (forms)"})
        self.colleague.sudo().company_id = nocode
        leave = (
            self.env["hr.leave"]
            .sudo()
            .with_company(nocode)
            .create(
                {
                    "employee_id": self.colleague.id,
                    "holiday_status_id": self.unpaid.id,
                    "request_date_from": date(2027, 4, 11),
                    "request_date_to": date(2027, 4, 12),
                }
            )
        )
        leave._action_validate(check_state=False)
        self.assertEqual(leave.state, "validate")
        self.assertFalse(leave.his_doc_ref)
        self.assertTrue(leave.his_certificate_document_id.file, "the form is still printed and filed")
        no_number = "has no Document Code"
        self.assertTrue(any(no_number in (m.body or "") for m in leave.message_ids))
        departure = (
            self.env["his.hr.departure"]
            .sudo()
            .with_company(nocode)
            .create(
                {
                    "employee_id": self.colleague.id,
                    "reason": "resignation",
                    "resignation_received_on": date(2027, 3, 9),
                    "notice_days": 30,
                    "effective_date": date(2027, 4, 8),
                }
            )
        )
        departure.action_register()
        self.assertEqual(departure.state, "in_progress")
        self.assertFalse(departure.his_clearance_ref)
        self.assertTrue(departure.action_his_print_clearance(), "the clearance still prints, without a number")
        self.env["his.hr.departure"]._cron_departures(date(2027, 4, 8))
        self.assertEqual(departure.state, "effective")
        self.assertFalse(departure.his_certificate_ref)
        self.assertTrue(any(no_number in (m.body or "") for m in departure.message_ids))
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027", "the HIS register is untouched")

    def test_start_date_is_the_current_employment(self):
        version = self.employee.sudo().version_id
        version.write(
            {
                "date_version": date(2020, 1, 1),
                "contract_date_start": date(2020, 1, 1),
                "contract_date_end": date(2021, 6, 30),
            }
        )
        # rehired three years later
        self.employee.sudo().create_version(
            {"date_version": date(2024, 9, 1), "contract_date_start": date(2024, 9, 1), "contract_date_end": False}
        )
        attestation = self.env["his.hr.work.attestation"].new({"employee_id": self.employee.id})
        self.assertEqual(attestation._his_doc_data()["start_date"], date(2024, 9, 1))
        version.active = False  # an archived old version changes nothing
        self.assertEqual(attestation._his_doc_data()["start_date"], date(2024, 9, 1))

    def test_morning_half_day_resumes_the_same_day(self):
        half = self.env["hr.leave.type"].create(
            {"name": "Half days (forms test)", "requires_allocation": False, "request_unit": "half_day"}
        )
        leave = self._leave(
            half,
            date(2027, 4, 5),
            date(2027, 4, 5),
            user=self.admin_user,
            request_date_from_period="am",
            request_date_to_period="am",
        )
        self.assertTrue(leave.request_unit_half)
        self.assertEqual(leave._his_doc_resume_day(), date(2027, 4, 5))
        afternoon = self._leave(
            half,
            date(2027, 4, 12),
            date(2027, 4, 12),
            user=self.admin_user,
            request_date_from_period="pm",
            request_date_to_period="pm",
        )
        self.assertGreater(afternoon._his_doc_resume_day(), date(2027, 4, 12))
