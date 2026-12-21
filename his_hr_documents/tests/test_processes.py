import base64
from datetime import date, datetime

import pytz
from odoo.addons.his_hr_leave.tests.common import HisLeaveCase
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, tagged
from odoo.tests.common import freeze_time
from odoo.tools.misc import file_open
from odoo.tools.safe_eval import safe_eval

from .test_company_documents import SHIPPED, pictures, read

TZ = pytz.timezone("Africa/Algiers")
# Tuesday 9 March 2027, 10:00 in Algiers.
NOW = "2027-03-09 09:00:00"


def utc(*args):
    return TZ.localize(datetime(*args)).astimezone(pytz.utc).replace(tzinfo=None)


@tagged("post_install", "-at_install")
class TestProcesses(HisLeaveCase):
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
        for emp in (cls.employee, cls.manager_emp, cls.admin_user.employee_id, cls.director_user.employee_id):
            emp.write({"tz": "Africa/Algiers", "resource_calendar_id": calendar.id})
        cls.exit_type = ref("his_hr_documents.leave_type_exit_permit")
        cls.mission_type = ref("his_hr_documents.leave_type_business_mission")
        Employee = cls.env["hr.employee"]
        cls.director_emp = Employee.create(
            {"name": cls.director_user.name, "user_id": cls.director_user.id, "tz": "Africa/Algiers"}
        )

    def _pdf(self, document):
        self.assertTrue(base64.b64decode(document.file).startswith(b"%PDF"))

    def _next_number(self, company=None, day=date(2027, 3, 9)):
        return (company or self.company)._his_doc_next_ref(day)

    # --- P1 exit / absence permit -------------------------------------------------

    def _permit(self, user=None, day=date(2027, 3, 10), start=9.0, end=11.0, employee=None, **kw):
        vals = {
            "employee_id": (employee or self.employee).id,
            "holiday_status_id": self.exit_type.id,
            "request_date_from": day,
            "request_date_to": day,
            "request_hour_from": start,
            "request_hour_to": end,
            "name": "Bank appointment",
        }
        vals.update(kw)
        return self.env["hr.leave"].with_user(user or self.employee_user).create(vals)

    def test_exit_permit_approved_by_the_manager_files_d3_without_number(self):
        self.assertTrue(self.employee_user.has_group("his_hr_leave.group_hr_employee"))
        permit = self._permit()
        self.assertEqual(permit.state, "confirm")
        self.assertFalse(permit.with_user(self.employee_user).can_validate, "nobody decides their own")
        with self.assertRaises(UserError):
            permit.with_user(self.employee_user).action_approve()
        permit.with_user(self.manager_user).action_approve()
        self.assertEqual(permit.state, "validate")
        doc = permit.sudo().his_certificate_document_id
        self.assertEqual(doc.type_id, self.env.ref("his_hr_documents.doc_type_exit_permit"))
        self.assertEqual(doc.confidentiality, "hr_restricted")
        self.assertEqual(doc.leave_id, permit)
        self._pdf(doc)
        doc.with_user(self.employee_user).read(["file_name"])  # in My Documents
        note = permit.sudo().message_ids.filtered(lambda m: m.attachment_ids and "validated" in (m.body or ""))
        self.assertTrue(note)
        self.assertIn(self.employee_user.partner_id, note.partner_ids)
        self.assertIn(self.admin_user.partner_id, note.partner_ids)
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027", "D3 takes no register number")
        # no leave certificate besides the form
        self.assertEqual(len(self.env["his.hr.document"].sudo().search([("leave_id", "=", permit.id)])), 1)

    def test_exit_permit_labels(self):
        permit = self._permit()
        self.assertIn("Bank appointment", permit.sudo().his_doc_reason)
        self.assertIn("10/03/2027", permit.his_doc_date)
        self.assertIn("09:00", permit.his_doc_exit_time)
        self.assertIn("10/03/2027 11:00", permit.his_doc_return)
        self.assertIn(self.manager_emp.name, permit.his_doc_manager)
        self.assertEqual(permit.his_doc_worker_term, "العامل")
        self.assertEqual(permit.his_doc_worker_term_bi, "بالعامل")
        self.assertEqual(permit.his_doc_accepted_box, "☐")

    def test_exit_permit_reason_and_before_the_exit(self):
        with self.assertRaises(ValidationError):
            self._permit(name=False)
        with self.assertRaises(ValidationError):
            self._permit(day=date(2027, 3, 9), start=8.0, end=9.5)  # already out
        with self.assertRaises(ValidationError):
            self._permit(user=self.admin_user, day=date(2027, 3, 9), start=8.0, end=9.5)  # no reason given
        late = self._permit(
            user=self.admin_user, day=date(2027, 3, 9), start=8.0, end=9.5, his_late_reason="Family emergency"
        )
        self.assertTrue(any("Family emergency" in (m.body or "") for m in late.sudo().message_ids))

    def test_exit_permit_of_hr_staff_is_decided_by_the_director(self):
        permit = self._permit(user=self.admin_user, employee=self.admin_user.employee_id)
        with self.assertRaises(UserError):
            permit.with_user(self.head_user).action_approve()
        permit.with_user(self.director_user).action_approve()
        self.assertEqual(permit.state, "validate")
        self.assertTrue(permit.sudo().his_certificate_document_id)

    def test_mission_type_is_hidden_and_closed(self):
        domain = safe_eval(self.env["hr.leave"]._fields["holiday_status_id"].domain)
        self.assertNotIn(self.mission_type, self.env["hr.leave.type"].with_user(self.employee_user).search(domain))
        self.assertIn(self.exit_type, self.env["hr.leave.type"].with_user(self.employee_user).search(domain))
        with self.assertRaises(UserError):
            self.env["hr.leave"].with_user(self.admin_user).create(
                {
                    "employee_id": self.employee.id,
                    "holiday_status_id": self.mission_type.id,
                    "request_date_from": date(2027, 3, 15),
                    "request_date_to": date(2027, 3, 15),
                }
            )

    # --- P2 mission order -----------------------------------------------------------

    def _mission(self, user=None, employee=None, start=(2027, 3, 15, 8, 0), end=(2027, 3, 17, 18, 0), **kw):
        vals = {
            "employee_id": (employee or self.employee).id,
            "destination": "Ministry, Algiers",
            "purpose": "Accreditation file",
            "transport": "company_vehicle",
            "date_departure": utc(*start),
            "date_return": utc(*end),
        }
        vals.update(kw)
        return self.env["his.hr.mission"].with_user(user or self.manager_user).create(vals)

    def test_mission_filed_by_the_manager_approved_by_the_director(self):
        mission = self._mission()
        mission.with_user(self.manager_user).action_his_submit()
        self.assertEqual(mission.state, "waiting")
        self.assertEqual(mission.sudo().activity_ids.user_id, self.director_user)
        for someone in (self.manager_user, self.admin_user, self.employee_user):
            with self.assertRaises(AccessError):
                mission.with_user(someone).action_his_approve()
        mission.with_user(self.director_user).action_his_approve()
        self.assertEqual(mission.state, "approved")
        self.assertEqual(mission.his_doc_ref, "N° 0001/RH/HIS/2027")
        self.assertEqual(mission.job_id, self.staff_job)
        self.assertEqual(mission.date_decided, date(2027, 3, 9))
        leave = mission.leave_id
        self.assertEqual(leave.holiday_status_id, self.mission_type)
        self.assertEqual(leave.state, "validate")
        self.assertEqual((leave.request_date_from, leave.request_date_to), (date(2027, 3, 15), date(2027, 3, 17)))
        self.assertFalse(
            self.env["his.hr.document"].sudo().search([("leave_id", "=", leave.id)]), "no leave certificate"
        )
        doc = mission.document_id
        self.assertEqual(doc.type_id, self.env.ref("his_hr_documents.doc_type_mission_order"))
        self._pdf(doc)
        doc.with_user(self.employee_user).read(["file_name"])
        self.assertIn("0001/RH/HIS/2027", mission.his_doc_ref_ar)
        self.assertIn("15/03/2027 08:00", mission.his_doc_departure)
        self.assertEqual(mission.his_doc_signatory, self.director_user.name)
        # a reprint takes no number
        self.env["ir.actions.report"]._render_py3o("his_hr_documents.report_mission_order", mission.ids)
        self.assertEqual(mission.his_doc_ref, "N° 0001/RH/HIS/2027")
        self.assertEqual(self._next_number(), "N° 0002/RH/HIS/2027")
        # the employee cannot cancel the mission time off
        with self.assertRaises(UserError):
            self.env["hr.holidays.cancel.leave"].with_user(self.employee_user).create(
                {"leave_id": leave.id, "reason": "x"}
            ).action_cancel_leave()

    def test_mission_who_files(self):
        with self.assertRaises(AccessError):
            self._mission(user=self.employee_user)
        with self.assertRaises(AccessError):
            self._mission(user=self.manager_user, employee=self.manager_emp)
        mission = self._mission(user=self.admin_user)
        self.assertEqual(mission.requested_by_id, self.admin_user)
        # the manager sees their team's orders, not their own
        self.assertTrue(self.env["his.hr.mission"].with_user(self.manager_user).search([("id", "=", mission.id)]))
        own = self._mission(user=self.admin_user, employee=self.manager_emp)
        with self.assertRaises(AccessError):
            own.with_user(self.manager_user).write({"destination": "Oran"})
        # the employee reads theirs and writes nothing but the actual return
        self.assertEqual(self.env["his.hr.mission"].with_user(self.employee_user).search([]), mission)
        with self.assertRaises(AccessError):
            mission.with_user(self.employee_user).write({"destination": "Paris"})

    def test_mission_form_by_the_manager(self):
        with Form(self.env["his.hr.mission"].with_user(self.manager_user)) as form:
            form.employee_id = self.employee
            form.destination = "Exam centre, Blida"
            form.purpose = "Supervision"
            form.date_departure = utc(2027, 3, 22, 8, 0)
            form.date_return = utc(2027, 3, 22, 17, 0)
        mission = form.record
        self.assertEqual(mission.state, "draft")
        mission.with_user(self.manager_user).action_his_submit()
        with self.assertRaises(UserError):
            mission.with_user(self.admin_user).write({"destination": "Oran"})

    def test_mission_of_the_director_is_decided_by_the_hr_manager(self):
        mission = self._mission(user=self.admin_user, employee=self.director_emp)
        mission.with_user(self.admin_user).action_his_submit()
        self.assertEqual(mission.sudo().activity_ids.user_id, self.head_user)
        with self.assertRaises(AccessError):
            mission.with_user(self.director_user).action_his_approve()
        mission.with_user(self.head_user).action_his_approve()
        self.assertEqual(mission.state, "approved")

    def test_mission_refusal_needs_a_reason(self):
        mission = self._mission()
        mission.with_user(self.manager_user).action_his_submit()
        with self.assertRaises(UserError):
            mission.with_user(self.director_user).action_his_refuse()
        mission.with_user(self.director_user).write({"refusal_reason": "Budget"})
        mission.with_user(self.director_user).action_his_refuse()
        self.assertEqual(mission.state, "refused")
        self.assertFalse(mission.leave_id)
        self.assertFalse(mission.his_doc_ref)
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027")

    def test_mission_overlap_blocks_and_weekend_takes_no_leave(self):
        permit = self._permit(day=date(2027, 3, 16))
        mission = self._mission()
        mission.with_user(self.manager_user).action_his_submit()
        with self.assertRaisesRegex(UserError, "Exit / Absence Permit"):
            mission.with_user(self.director_user).action_his_approve()
        self.assertEqual(mission.state, "waiting")
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027", "no number taken")
        permit.sudo()._force_cancel("test")
        # A weekend of the employee's schedule: no working time, no time off, the order is still approved
        weekend = self._mission(start=(2027, 3, 20, 8, 0), end=(2027, 3, 21, 18, 0))
        weekend.with_user(self.manager_user).action_his_submit()
        weekend.with_user(self.director_user).action_his_approve()
        self.assertEqual(weekend.state, "approved")
        self.assertFalse(weekend.leave_id)

    def test_mission_overlap_is_checked_on_the_whole_days_of_its_leave(self):
        # A morning permit, a mission the same afternoon: the mission time off covers the whole day.
        self._permit(day=date(2027, 3, 22), start=8.0, end=12.0)
        mission = self._mission(start=(2027, 3, 22, 13, 0), end=(2027, 3, 22, 17, 0))
        mission.with_user(self.manager_user).action_his_submit()
        with self.assertRaisesRegex(UserError, "Exit / Absence Permit"):
            mission.with_user(self.director_user).action_his_approve()
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027", "no number taken")

    def test_mission_on_a_public_holiday_takes_no_leave(self):
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Public holiday (test)",
                "date_from": utc(2027, 3, 22, 0, 0),
                "date_to": utc(2027, 3, 22, 23, 59),
                "calendar_id": self.company.resource_calendar_id.id,
            }
        )
        mission = self._mission(start=(2027, 3, 22, 8, 0), end=(2027, 3, 22, 17, 0))
        mission.with_user(self.manager_user).action_his_submit()
        mission.with_user(self.director_user).action_his_approve()
        self.assertEqual(mission.state, "approved")
        self.assertFalse(mission.leave_id)

    def test_mission_type_cannot_be_put_on_a_pending_leave(self):
        permit = self._permit()
        with self.assertRaisesRegex(UserError, "mission"):
            permit.with_user(self.employee_user).write({"holiday_status_id": self.mission_type.id})

    def test_mission_decider_is_never_the_employee_or_the_filer(self):
        # The Director files the HR Manager's mission, the HR Manager files the Director's: nobody is left.
        head_emp = self.head_user.employee_id
        for filer, employee in ((self.director_user, head_emp), (self.head_user, self.director_emp)):
            mission = (
                self.env["his.hr.mission"]
                .with_user(filer)
                .sudo()
                .create(
                    {
                        "employee_id": employee.id,
                        "destination": "Ministry, Algiers",
                        "purpose": "Accreditation file",
                        "date_departure": utc(2027, 3, 15, 8, 0),
                        "date_return": utc(2027, 3, 15, 17, 0),
                    }
                )
            )
            with self.assertRaisesRegex(UserError, "Nobody can decide"):
                mission.with_user(filer).action_his_submit()
            self.assertEqual(mission.state, "draft")
        # The HR Manager's mission filed by HR Administration: the Director decides.
        mission = self._mission(user=self.admin_user, employee=head_emp)
        mission.with_user(self.admin_user).action_his_submit()
        self.assertEqual(mission.sudo().activity_ids.user_id, self.director_user)
        mission.with_user(self.director_user).action_his_approve()
        self.assertEqual(mission.state, "approved")

    def test_mission_cancel_after_approval_and_done(self):
        mission = self._mission()
        mission.with_user(self.manager_user).action_his_submit()
        mission.with_user(self.director_user).action_his_approve()
        with self.assertRaises(AccessError):
            mission.with_user(self.manager_user).action_his_cancel()
        with self.assertRaises(UserError):
            mission.with_user(self.admin_user).action_his_cancel()
        mission.with_user(self.admin_user).write({"cancel_reason": "Meeting postponed"})
        mission.with_user(self.admin_user).action_his_cancel()
        self.assertEqual(mission.state, "cancelled")
        self.assertEqual(mission.leave_id.state, "cancel")
        self.assertIn("cancelled", mission.document_id.file_name)

        second = self._mission(start=(2027, 3, 22, 8, 0), end=(2027, 3, 24, 18, 0))
        second.with_user(self.manager_user).action_his_submit()
        second.with_user(self.director_user).action_his_approve()
        second.with_user(self.employee_user).write({"actual_return": utc(2027, 3, 25, 12, 0)})
        with self.assertRaises(ValidationError):
            second.with_user(self.employee_user).action_his_done()  # later: a new order
        second.with_user(self.employee_user).write({"actual_return": utc(2027, 3, 23, 12, 0)})
        old = second.leave_id
        second.with_user(self.employee_user).action_his_done()
        self.assertEqual(second.state, "done")
        self.assertEqual(old.state, "cancel")
        self.assertEqual(second.leave_id.request_date_to, date(2027, 3, 23))
        self.assertEqual(second.leave_id.state, "validate")

    def test_mission_number_follows_the_employee_company_and_letterhead(self):
        htc = self.env["res.company"].create({"name": "HTC (test)", "his_doc_code": "HTC"})
        htc.his_hr_director_user_id = self.director_user
        self.director_user.write({"company_ids": [(4, htc.id)]})
        self.manager_user.write({"company_ids": [(4, htc.id)]})
        self.employee.sudo().write({"company_id": htc.id})
        mission = self._mission().with_context(allowed_company_ids=[self.company.id, htc.id])
        mission.with_user(self.manager_user).action_his_submit()
        mission.with_user(self.director_user).with_context(
            allowed_company_ids=[self.company.id, htc.id]
        ).action_his_approve()
        self.assertEqual(mission.his_doc_ref, "N° 0001/RH/HTC/2027")
        odt = self.env["ir.actions.report"]._his_render_py3o_as(
            "his_hr_documents.report_mission_order", mission.ids, "odt"
        )
        self.assertEqual(
            pictures(odt), {"lh_first": read(SHIPPED % "htc_first"), "lh_next": read(SHIPPED % "htc_next")}
        )
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027", "the HIS register is untouched")

    # --- P3 work attestation --------------------------------------------------------

    def _complete_file(self, employee=None):
        (employee or self.employee).sudo().write(
            {
                "birthday": date(1990, 5, 4),
                "place_of_birth": "Blida",
                "ssnid": "900504123456",
                "private_street": "12 rue des Oliviers",
                "private_city": "Alger",
            }
        )

    def test_attestation_requested_generated_handed(self):
        with Form(self.env["his.hr.work.attestation"].with_user(self.employee_user)) as form:
            form.purpose = "Bank"
            form.copies = 2
        attestation = form.record
        self.assertEqual(attestation.employee_id, self.employee)
        self.assertEqual(attestation.state, "requested")
        self.assertEqual(attestation.sudo().activity_ids.user_id, self.admin_user)
        with self.assertRaises(ValidationError):
            self.env["his.hr.work.attestation"].with_user(self.employee_user).create({})  # one open request
        with self.assertRaises(AccessError):
            attestation.with_user(self.employee_user).action_his_generate()
        with self.assertRaisesRegex(UserError, "date of birth.*social security number"):
            attestation.with_user(self.admin_user).action_his_generate()
        self._complete_file()
        attestation.with_user(self.admin_user).action_his_generate()
        self.assertEqual(attestation.state, "ready")
        self.assertEqual(attestation.his_doc_ref, "N° 0001/RH/HIS/2027")
        doc = attestation.document_id
        self.assertEqual(doc.type_id.confidentiality, "hr_restricted")
        self.assertTrue(doc.type_id.employee_visible)
        self._pdf(doc)
        doc.with_user(self.employee_user).read(["file_name"])
        self.assertFalse(
            self.env["his.hr.document"].with_user(self.manager_user).search([("id", "=", doc.id)]),
            "the manager does not read it",
        )
        self.assertEqual(attestation.his_doc_birth_date, "04/05/1990")
        self.assertEqual(attestation.his_doc_start_date, "01/01/2026")
        self.assertEqual(attestation.his_doc_job, self.staff_job.name)
        self.assertEqual(attestation.his_doc_home, "12 rue des Oliviers, Alger")
        self.assertEqual(attestation.his_doc_legal_name, "SARL HIGHER INSTITUTE OF SCIENCES")
        with self.assertRaises(AccessError):
            attestation.with_user(self.employee_user).action_his_cancel()  # ready: HR only
        attestation.with_user(self.admin_user).action_his_handed()
        self.assertEqual(attestation.state, "handed")
        self.assertEqual(self._next_number(), "N° 0002/RH/HIS/2027")
        # closed: a new request is possible
        self.env["his.hr.work.attestation"].with_user(self.employee_user).create({})

    def test_attestation_access_and_separation(self):
        with self.assertRaises(AccessError):
            self.env["his.hr.work.attestation"].with_user(self.employee_user).create(
                {"employee_id": self.manager_emp.id}
            )
        mine = self.env["his.hr.work.attestation"].with_user(self.employee_user).create({})
        self.assertFalse(
            self.env["his.hr.work.attestation"].with_user(self.manager_user).search([("id", "=", mine.id)])
        )
        mine.with_user(self.employee_user).action_his_cancel()
        self.assertEqual(mine.state, "cancelled")
        hr_own = (
            self.env["his.hr.work.attestation"]
            .with_user(self.admin_user)
            .create({"employee_id": self.admin_user.employee_id.id})
        )
        self._complete_file(self.admin_user.employee_id)
        self.admin_user.employee_id.sudo().contract_date_start = date(2025, 9, 1)
        with self.assertRaises(AccessError):
            hr_own.with_user(self.admin_user).action_his_generate()
        self.admin_user.employee_id.sudo().job_id = self.staff_job
        hr_own.with_user(self.head_user).action_his_generate()
        self.assertEqual(hr_own.state, "ready")
        with self.assertRaises(ValidationError):
            self.env["his.hr.work.attestation"].with_user(self.admin_user).create(
                {"employee_id": self.employee.id, "copies": 6}
            )

    def test_attestation_refused_to_hourly_teachers(self):
        self.teacher.sudo().version_id.contract_type_id = self.env.ref("his_hr_base.contract_type_dz_vacataire")
        self.assertTrue(self.teacher.sudo().his_is_vacataire)
        with self.assertRaisesRegex(ValidationError, "teaching attestation"):
            self.env["his.hr.work.attestation"].with_user(self.admin_user).create({"employee_id": self.teacher.id})

    # --- Templates ------------------------------------------------------------------------

    def test_templates_render_to_pdf(self):
        self._complete_file()
        permit = self._permit()
        mission = self._mission()
        attestation = (
            self.env["his.hr.work.attestation"].with_user(self.admin_user).create({"employee_id": self.employee.id})
        )
        Report = self.env["ir.actions.report"]
        for xmlid, record in (
            ("his_hr_documents.report_exit_permit", permit),
            ("his_hr_documents.report_mission_order", mission),
            ("his_hr_documents.report_work_attestation", attestation),
        ):
            with self.subTest(xmlid):
                report = self.env.ref(xmlid)
                self.assertTrue(report.his_company_letterhead)
                with file_open(f"his_hr_documents/{report.py3o_template_fallback}", "rb") as f:
                    self.assertTrue(f.read().startswith(b"PK"))
                pdf, _type = Report._render_py3o(xmlid, record.ids)
                self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertEqual(self._next_number(), "N° 0001/RH/HIS/2027", "a test render takes no number")

    def test_print_rights(self):
        mission = self._mission()
        attestation = self.env["his.hr.work.attestation"].with_user(self.employee_user).create({})
        Report = self.env["ir.actions.report"]
        with self.assertRaises(AccessError):
            Report.with_user(self.manager_user)._render_py3o("his_hr_documents.report_mission_order", mission.ids)
        with self.assertRaises(AccessError):
            Report.with_user(self.employee_user)._render_py3o(
                "his_hr_documents.report_work_attestation", attestation.ids
            )
        templates = self.env.ref("his_hr_documents.action_his_hr_document_templates")
        shown = self.env["ir.actions.report"].with_user(self.admin_user).search(safe_eval(templates.domain))
        for xmlid in ("report_exit_permit", "report_mission_order", "report_work_attestation"):
            self.assertIn(self.env.ref(f"his_hr_documents.{xmlid}"), shown)
