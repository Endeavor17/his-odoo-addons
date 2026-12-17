from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import freeze_time

from .common import HisAcadCase
from .test_contract import ContractMixin
from .test_interview import InterviewMixin

# The real list (Faculty Affairs, 2026-12-14): the CV is no longer asked.
PIECES = ("id_card", "photo", "diplomas", "bank", "employer_authorisation", "social_security", "rank_decision")
YEARLY = ("employer_authorisation", "rank_decision")


@tagged("post_install", "-at_install")
class TestContractFile(ContractMixin, InterviewMixin, HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()
        Users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.it = Users.create(
            {
                "name": "IT badge",
                "login": "acad.it@his.test",
                "group_ids": [(6, 0, [cls.env.ref("his_hr_dossier.group_hr_it").id])],
            }
        )
        cls.env.company.his_hr_it_user_id = cls.it

    def _to_send(self, email="teacher@example.dz", person=None):
        person = person or self._person(name=email.split("@")[0])
        person.email = email
        contract = self._make(self._sheet(person))
        contract.sudo().state = "checked"  # spec 2026-12-17: sent before it is printed
        return contract

    def _send(self, contract):
        contract.with_user(self.users["hr"]).action_send()

    def _docs(self, contract):
        return contract.employee_id.sudo().his_document_ids.filtered("type_id.his_academic")

    def _accept_all(self, contract, user=None):
        for doc in self._docs(contract).sudo():
            doc.write({"file": b"UEsDBA==", "file_name": "piece.pdf", "state": "uploaded"})
        self._docs(contract).with_user(user or self.users["hr"]).action_accept()

    def test_send_invites_teacher_and_lists_pieces(self):
        contract = self._to_send()
        self._send(contract)
        self.assertEqual(contract.state, "documents")
        user = contract.person_id.partner_id.user_ids
        self.assertEqual(len(user), 1)
        self.assertTrue(user._is_portal())
        self.assertEqual(
            set(self._docs(contract).type_id.ids),
            {self.env.ref(f"his_hr_academic.doc_type_acad_{k}").id for k in PIECES},
        )
        self.assertEqual(set(self._docs(contract).mapped("state")), {"missing"})
        mails = self._mails("teacher@example.dz")
        self.assertTrue(mails.filtered(lambda m: "/my/teaching" in m.body_html), "the contract mail links the portal")
        self.assertIn(self.env.ref("his_hr_academic.doc_type_acad_photo").name, " ".join(mails.mapped("body_html")))
        self.assertIn("Documents requested", contract.sudo().his_step_ids.mapped("step"))

    # --- Spec 2026-12-17: documents first, the contract printed for signing ----------------

    def _checked(self, email="checked@example.dz"):
        person = self._person(name=email.split("@")[0])
        person.email = email
        contract = self._make(self._sheet(person))
        contract.with_user(self.users["hr"]).action_check()
        return contract

    def test_send_asks_for_pieces_without_a_contract(self):
        contract = self._checked()
        self._send(contract)
        self.assertEqual(contract.state, "documents")
        self.assertFalse(contract.pdf_id)
        mails = self._mails("checked@example.dz").filtered(lambda m: m.model == "his.acad.contract")
        self.assertTrue(mails)
        self.assertFalse(mails.attachment_ids, "nothing is printed yet")

    def test_generate_comes_after_the_file(self):
        contract = self._checked(email="order@example.dz")
        hr = contract.with_user(self.users["hr"])
        with self.assertRaises(UserError):
            hr.action_generate()
        self._send(contract)
        self._accept_all(contract)
        self.assertEqual(contract.state, "complete")
        with self.assertRaises(UserError):
            hr.action_convene()
        hr.action_generate()
        self.assertEqual(contract.state, "generated")
        self.assertTrue(contract.pdf_id)
        hr.action_convene()
        self.assertEqual(contract.state, "convened")

    def test_rates_and_university_until_print(self):
        contract = self._checked(email="window@example.dz")
        hr = contract.with_user(self.users["hr"])
        line = contract.line_ids.with_user(self.users["hr"])
        for state in ("documents", "complete"):
            contract.sudo().state = state
            hr.home_university = f"Université {state}"
            line.write({"hourly_rate": 3100, "rate_reason": "Exception"})
        contract.sudo().state = "generated"
        with self.assertRaises(UserError):
            hr.home_university = "Too late"
        with self.assertRaises(UserError):
            line.write({"hourly_rate": 3200})

    def test_send_survives_a_mail_server_down(self):
        contract = self._to_send(email="smtp.down@example.dz")
        Users = type(self.env["res.users"])
        with patch.object(Users, "action_reset_password", side_effect=UserError("Could not contact the mail server")):
            self._send(contract)
        self.assertEqual(contract.state, "documents")
        user = contract.person_id.partner_id.user_ids
        invite = (
            self.env["mail.mail"]
            .sudo()
            .search(
                [("email_to", "ilike", "smtp.down@example.dz"), ("model", "=", "res.users"), ("res_id", "=", user.id)]
            )
        )
        self.assertTrue(invite, "the invitation waits in the mail queue")

    def test_send_former_staff_with_archived_login(self):
        former = self.env["hr.employee"].create(
            {"name": "Former Login", "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_cdi").id}
        )
        user = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Former Login",
                    "login": "former.login@his.test",
                    "group_ids": [(6, 0, self.env.ref("base.group_user").ids)],
                }
            )
        )
        former.user_id = user
        former.person_id.sudo().write(
            {"type_personne": "enseignant", "rang_academique": "MAA", "email": "former.login@example.dz"}
        )
        user.active = False
        former.action_archive()
        contract = self._to_send(email="former.login@example.dz", person=former.person_id)
        with self.assertRaises(UserError):
            self._send(contract)

    def test_send_without_email_is_refused(self):
        contract = self._to_send()
        contract.person_id.sudo().email = False
        with self.assertRaises(UserError):
            self._send(contract)

    def test_send_by_faculty_affairs_from_generated_only(self):
        contract = self._make(self._sheet(self._person(name="Not yet")))
        with self.assertRaises(UserError):
            self._send(contract)
        contract.sudo().state = "checked"
        for user in (self.users["pedagogy"], self.users["director"], self.plain):
            with self.assertRaises(AccessError):
                contract.with_user(user).action_send()

    def test_complete_when_all_pieces_accepted(self):
        contract = self._to_send()
        self._send(contract)
        self._accept_all(contract)
        self.assertEqual(contract.state, "complete")
        self.assertIn("File complete", contract.sudo().his_step_ids.mapped("step"))
        self.assertTrue(contract.activity_ids.filtered(lambda a: a.user_id == self.users["hr"]))

    def _ref(self, key):
        return self.env.ref(f"his_hr_academic.doc_type_acad_{key}")

    def test_real_pieces_list(self):
        asked = self.env["his.hr.document.type"].search([("his_academic", "=", True)])
        self.assertEqual(set(asked.ids), {self._ref(k).id for k in PIECES})
        self.assertFalse(self._ref("cv").active, "the CV comes with the application")
        self.assertEqual(
            {k for k in PIECES if self._ref(k).his_acad_yearly}, set(YEARLY), "only these two are renewed each year"
        )
        self.assertTrue(all(self._ref(k).multiple for k in YEARLY))

    def test_yearly_piece_before_june_does_not_count(self):
        contract = self._to_send()  # spring 2026-2027: the year starts on 1 June 2026
        self._send(contract)
        self._accept_all(contract)
        self.assertEqual(contract.state, "complete")
        authorisation = self._docs(contract).filtered(lambda d: d.type_id == self._ref("employer_authorisation"))
        for checked_on, missing in ((False, True), ("2026-05-31", True), ("2026-06-01", False)):
            authorisation.sudo().checked_on = checked_on
            self.assertEqual(self._ref("employer_authorisation") in contract._his_missing_pieces(), missing, checked_on)

    def test_next_year_asks_the_yearly_pieces_again(self):
        first = self._to_send()
        with freeze_time("2026-12-01"):  # last year's pieces, accepted before 1 June 2027 whatever today is
            self._send(first)
            self._accept_all(first)
        fall = self.env["his.academic.semester"].create(
            {"academic_year": "2027-2028", "season": "fall", "date_start": "2027-10-01", "date_end": "2028-02-01"}
        )
        second = self._make(self._sheet(first.person_id, semester=fall))
        second.sudo().state = "checked"
        with freeze_time("2027-09-01"):  # sent the next year, as in real life
            self._send(second)
        self.assertEqual(second.state, "documents", "last year's authorisation and rank decision do not count")
        pending = self._docs(second).filtered(lambda d: d.state == "missing")
        self.assertEqual(set(pending.type_id.ids), {self._ref(k).id for k in YEARLY})
        self.assertEqual(
            second.piece_ids.filtered(lambda d: d.type_id == self._ref("employer_authorisation")),
            pending.filtered(lambda d: d.type_id == self._ref("employer_authorisation")),
            "the file shows this year's request, not last year's paper",
        )

    def test_two_contracts_of_a_year_ask_a_yearly_piece_once(self):
        first = self._to_send()
        self._send(first)
        fall = self.env["his.academic.semester"].create(
            {"academic_year": "2026-2027", "season": "fall", "date_start": "2026-10-17", "date_end": "2027-02-04"}
        )
        second = self._make(self._sheet(first.person_id, semester=fall))
        second.sudo().state = "checked"
        self._send(second)
        authorisations = self._docs(second).filtered(lambda d: d.type_id == self._ref("employer_authorisation"))
        self.assertEqual(len(authorisations), 1)

    def test_reminder_opens_a_slot_for_a_piece_added_later(self):
        # Review 4 I1: a type added after the send (the upgrade adds two) gets a request.
        contract = self._to_send()
        self._send(contract)
        new_type = self.env["his.hr.document.type"].create(
            {
                "name": "Teacher: new piece",
                "his_academic": True,
                "contract_type_ids": [(4, self.env.ref("his_hr_base.contract_type_dz_vacataire").id)],
            }
        )
        self.env["his.acad.contract"]._cron_his_acad_piece_reminders()
        self.assertIn(new_type, self._docs(contract).type_id)

    def test_yearly_piece_accepted_after_the_send_counts(self):
        # Review 4 I2: next year's contract sent and its authorisation accepted in May.
        first = self._to_send()
        with freeze_time("2026-12-01"):  # last year's pieces, accepted before 1 June 2027 whatever today is
            self._send(first)
            self._accept_all(first)
        fall = self.env["his.academic.semester"].create(
            {"academic_year": "2027-2028", "season": "fall", "date_start": "2027-10-01", "date_end": "2028-02-01"}
        )
        second = self._make(self._sheet(first.person_id, semester=fall))
        second.sudo().state = "checked"
        with freeze_time("2027-05-10"):
            self._send(second)
        with freeze_time("2027-05-20"):
            self._accept_all(second)
        self.assertEqual(second.state, "complete")

    def test_new_upload_reopens_only_files_that_miss_it(self):
        # Review 4 I3: last year's complete file stays complete when this year's request is sent back.
        first = self._to_send()
        with freeze_time("2026-12-01"):  # last year's pieces, accepted before 1 June 2027 whatever today is
            self._send(first)
            self._accept_all(first)
        fall = self.env["his.academic.semester"].create(
            {"academic_year": "2027-2028", "season": "fall", "date_start": "2027-10-01", "date_end": "2028-02-01"}
        )
        second = self._make(self._sheet(first.person_id, semester=fall))
        second.sudo().state = "checked"
        self._send(second)
        pending = self._docs(second).filtered(lambda d: d.state == "missing")[:1]
        pending.sudo().write({"file": b"UEsDBA==", "file_name": "piece.pdf", "state": "uploaded"})
        self.assertEqual(first.state, "complete")

    def test_pending_piece_of_a_type_no_longer_asked_is_hidden(self):
        # Review 4 I4: a CV request still waiting when the type was archived.
        contract = self._to_send()
        self._send(contract)
        cv = self.env.ref("his_hr_academic.doc_type_acad_cv")
        pending_cv = (
            self.env["his.hr.document"].sudo().create({"employee_id": contract.employee_id.id, "type_id": cv.id})
        )
        self.assertNotIn(pending_cv, contract.piece_ids)

    def test_staff_who_teaches_needs_no_pieces(self):
        staff = self.env["hr.employee"].create(
            {"name": "Staff Teacher", "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_cdi").id}
        )
        staff.person_id.sudo().write({"type_personne": "enseignant", "rang_academique": "MAA"})
        staff.work_contact_id.email = "staff.teacher@example.dz"
        contract = self._to_send(email="staff.teacher@example.dz", person=staff.person_id)
        self._send(contract)
        self.assertEqual(contract.state, "complete")
        self.assertFalse(self._docs(contract))

    def test_faculty_affairs_checks_teacher_pieces_only(self):
        contract = self._to_send()
        self._send(contract)
        staff_type = self.env["his.hr.document.type"].create({"name": "Staff only piece"})
        staff_doc = self.env["his.hr.document"].create(
            {"employee_id": contract.employee_id.id, "type_id": staff_type.id, "state": "uploaded"}
        )
        Doc = self.env["his.hr.document"].with_user(self.users["hr"])
        self.assertEqual(Doc.search([("employee_id", "=", contract.employee_id.id)]), self._docs(contract))
        with self.assertRaises(AccessError):
            staff_doc.with_user(self.users["hr"]).action_accept()
        photo = self._docs(contract).filtered(
            lambda d: d.type_id == self.env.ref("his_hr_academic.doc_type_acad_photo")
        )
        photo.sudo().write({"file": b"UEsDBA==", "file_name": "p.jpg", "state": "uploaded"})
        photo.with_user(self.users["hr"]).action_reject("Blurred photo")
        self.assertEqual((photo.state, photo.reject_reason), ("rejected", "Blurred photo"))
        with self.assertRaises(AccessError):
            photo.with_user(self.users["pedagogy"]).action_accept()

    def test_photo_accepted_asks_it_for_badge(self):
        contract = self._to_send()
        self._send(contract)
        employee = contract.employee_id.sudo()
        self.assertEqual(employee.his_badge_state, "none")
        photo = self._docs(contract).filtered(
            lambda d: d.type_id == self.env.ref("his_hr_academic.doc_type_acad_photo")
        )
        photo.sudo().write({"file": b"UEsDBA==", "file_name": "p.jpg", "state": "uploaded"})
        photo.with_user(self.users["hr"]).action_accept()
        self.assertEqual(employee.his_badge_state, "requested")
        self.assertTrue(employee.activity_ids.filtered(lambda a: a.user_id == self.it))

    def test_badge_task_links_the_public_profile_and_closes_for_any_it(self):
        # IT cannot open hr.employee: the task carries the public profile (Badge Ready lives
        # there), and the button closes the task even when another IT member presses it.
        contract = self._to_send(email="badge.link@example.dz")
        employee = contract.employee_id.sudo()
        employee._his_badge_request()
        task = employee.activity_ids.filtered(lambda a: a.user_id == self.it)
        self.assertIn(f"/odoo/hr.employee.public/{employee.id}", str(task.note))
        other_it = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "IT colleague",
                    "login": "acad.it2@his.test",
                    "group_ids": [(6, 0, [self.env.ref("his_hr_dossier.group_hr_it").id])],
                }
            )
        )
        self.env["hr.employee.public"].with_user(other_it).browse(employee.id).action_his_badge_ready()
        self.assertEqual(employee.his_badge_state, "ready")
        self.assertFalse(employee.activity_ids.filtered(lambda a: a.user_id == self.it), "task closed")
        employee._his_badge_disable_request()
        task = employee.activity_ids.filtered(lambda a: a.user_id == self.it)
        self.assertIn(f"/odoo/hr.employee.public/{employee.id}", str(task.note))
        self.env["hr.employee.public"].with_user(other_it).browse(employee.id).action_his_badge_disable()
        self.assertFalse(employee.activity_ids.filtered(lambda a: a.user_id == self.it))

    def test_badge_by_role(self):
        contract = self._to_send()
        employee = contract.employee_id
        employee.sudo().his_badge_state = "requested"
        with self.assertRaises(AccessError):
            employee.with_user(self.users["hr"]).action_his_badge_ready()
        employee.with_user(self.it).action_his_badge_ready()
        self.assertEqual(employee.sudo().his_badge_state, "ready")
        for user in (self.it, self.plain):
            with self.assertRaises(AccessError):
                employee.with_user(user).action_his_badge_handed()
        employee.with_user(self.users["hr"]).action_his_badge_handed()
        self.assertEqual(employee.sudo().his_badge_state, "handed")
        with self.assertRaises(AccessError):
            employee.with_user(self.users["hr"]).write({"his_badge_state": "ready"})

    def test_reminders_every_three_days_then_todo(self):
        contract = self._to_send(email="late@example.dz")
        self._send(contract)
        Contract = self.env["his.acad.contract"]
        today = fields.Date.today()
        sent = len(self._mails("late@example.dz"))
        Contract._cron_his_acad_piece_reminders(today=today + timedelta(days=2))
        self.assertEqual(len(self._mails("late@example.dz")), sent, "not before three days")
        for n in range(1, 6):
            Contract._cron_his_acad_piece_reminders(today=today + timedelta(days=3 * n))
        self.assertEqual(len(self._mails("late@example.dz")), sent + 5)
        Contract._cron_his_acad_piece_reminders(today=today + timedelta(days=18))
        Contract._cron_his_acad_piece_reminders(today=today + timedelta(days=21))
        self.assertEqual(len(self._mails("late@example.dz")), sent + 5, "five reminders, then a person acts")
        todo = contract.activity_ids.filtered(lambda a: a.user_id == self.users["hr"])
        self.assertEqual(len(todo), 1)

    def test_faculty_affairs_cannot_move_retype_or_force_accept_pieces(self):
        contract = self._to_send()
        self._send(contract)
        staff = self.env["hr.employee"].create({"name": "Staff Other"})
        staff_type = self.env["his.hr.document.type"].create({"name": "Staff piece"})
        piece = self._docs(contract)[:1].with_user(self.users["hr"])
        for vals in ({"employee_id": staff.id}, {"type_id": staff_type.id}, {"state": "accepted"}):
            with self.assertRaises(AccessError):
                piece.write(vals)
        with self.assertRaises(AccessError):
            self.env["his.hr.document"].with_user(self.users["hr"]).create(
                {"employee_id": staff.id, "type_id": self.env.ref("his_hr_academic.doc_type_acad_id_card").id}
            )
        with self.assertRaises(UserError):
            piece.action_accept()  # no file yet

    def test_faculty_affairs_cannot_forge_check_trace_or_swap_accepted_file(self):
        contract = self._to_send()
        self._send(contract)
        self._accept_all(contract)
        piece = self._docs(contract)[:1]
        hr = piece.with_user(self.users["hr"])
        for vals in ({"checked_by_id": self.plain.id}, {"checked_on": "2020-01-01"}, {"state": "rejected"}):
            with self.assertRaises(AccessError):
                hr.write(vals)
        hr.write({"file": b"UEsDBA==", "file_name": "new.pdf"})
        self.assertEqual(piece.state, "uploaded", "a new file is checked again")
        self.assertEqual(contract.state, "documents", "and the file is open again")

    def test_faculty_affairs_rejects_through_the_wizard(self):
        contract = self._to_send()
        self._send(contract)
        piece = self._docs(contract)[:1]
        piece.sudo().write({"file": b"UEsDBA==", "file_name": "p.pdf", "state": "uploaded"})
        wizard = (
            self.env["his.hr.document.reject.wizard"]
            .with_user(self.users["hr"])
            .create({"document_id": piece.id, "reason": "Unreadable"})
        )
        wizard.action_reject()
        self.assertEqual(
            (piece.state, piece.reject_reason, piece.checked_by_id), ("rejected", "Unreadable", self.users["hr"])
        )

    def test_returning_former_staff_gets_teacher_pieces(self):
        former = self.env["hr.employee"].create(
            {"name": "Former Staff", "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_cdi").id}
        )
        former.person_id.sudo().write({"type_personne": "enseignant", "rang_academique": "MAA"})
        former.work_contact_id.email = "former.staff@example.dz"
        former.action_archive()
        contract = self._to_send(email="former.staff@example.dz", person=former.person_id)
        self._send(contract)
        self.assertEqual(contract.state, "documents")
        self.assertEqual(len(self._docs(contract)), len(PIECES))

    def test_send_reactivates_archived_portal_user(self):
        contract = self._to_send(email="archived.portal@example.dz")
        self._send(contract)
        user = contract.person_id.partner_id.user_ids
        user.sudo().active = False
        second = self._make(
            self._sheet(
                contract.person_id,
                semester=self.env["his.academic.semester"].create(
                    {
                        "academic_year": "2027-2028",
                        "season": "fall",
                        "date_start": "2027-10-01",
                        "date_end": "2028-02-01",
                    }
                ),
            )
        )
        second.sudo().state = "checked"
        self._send(second)
        self.assertTrue(user.active)

    def test_reject_after_complete_reopens_file(self):
        contract = self._to_send()
        self._send(contract)
        self._accept_all(contract)
        self.assertEqual(contract.state, "complete")
        self._docs(contract)[:1].with_user(self.users["hr"]).action_reject("Expired ID card")
        self.assertEqual(contract.state, "documents")

    def test_badge_buttons_reachable_by_it_and_fa(self):
        contract = self._to_send()
        employee = contract.employee_id
        employee.sudo().his_badge_state = "requested"
        self.env.flush_all()  # hr.employee.public is an SQL view
        public = self.env["hr.employee.public"].with_user(self.it).browse(employee.id)
        self.assertEqual(public.his_badge_state, "requested")
        public.action_his_badge_ready()
        self.assertEqual(employee.sudo().his_badge_state, "ready")
        contract.with_user(self.users["hr"]).action_badge_handed()
        self.assertEqual(employee.sudo().his_badge_state, "handed")
        self.assertIn("Badge handed over", contract.sudo().his_step_ids.mapped("step"))
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).action_badge_handed()

    def test_convene_needs_the_printed_contract(self):
        contract = self._to_send()
        self._send(contract)
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).action_convene()
        self._accept_all(contract)
        with self.assertRaises(UserError):
            contract.with_user(self.users["hr"]).action_convene()
        contract.with_user(self.users["hr"]).action_generate()
        with self.assertRaises(AccessError):
            contract.with_user(self.users["pedagogy"]).action_convene()
        contract.with_user(self.users["hr"]).action_convene()
        self.assertEqual(contract.state, "convened")
        self.assertIn("Teacher convened", contract.sudo().his_step_ids.mapped("step"))
