import re
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_offer import OfferMixin
from .test_pay_run import PayMixin


@tagged("post_install", "-at_install")
class TestModuleChanges(OfferMixin, PayMixin, HisAcadCase):
    """Spec 2026-12-17: a teacher's modules change until the contract goes to the director."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._contract_setup()

    def _two_modules(self, name="Enseignant Changes"):
        person = self._person(name=name)
        sheet = self._sheet(person, modes=("classroom", "classroom"), modules=[self.mod_a, self.mod_b])
        contract = self._make(sheet)
        line_a, line_b = contract.line_ids.sorted("id")
        return contract, line_a, line_b

    # --- Task 1: printed lines and labels ---------------------------------------------

    def test_printed_lines_leave_out_untaught_drops(self):
        contract, line_a, line_b = self._two_modules()
        line_a.sudo().write({"drop_state": "dropped", "hours_taught": 0})
        self.assertEqual(contract.print_line_ids, line_b)
        line_a.sudo().hours_taught = 6
        self.assertEqual(contract.print_line_ids, line_a | line_b)
        line_a.sudo().write({"drop_state": "replaced", "hours_taught": 0})
        self.assertEqual(contract.print_line_ids, line_b)

    def test_contract_labels_count_hours_taught(self):
        contract, line_a, line_b = self._two_modules()
        self.assertEqual(line_a.planned_hours, 18)
        line_a.sudo().write({"drop_state": "dropped", "hours_taught": 6})
        self.assertEqual(contract.weekly_lecture_label, "1.5")
        self.assertEqual(contract.semester_hours_label, "24")
        self.assertIn(self.mod_a.name, contract.modules_label)
        self.assertIn(self.mod_b.name, contract.modules_label)
        self.assertEqual(line_a.hours_label, "6")
        # Final review C1: the line amount printed follows the hours taught.
        self.assertEqual(line_a.amount_label, f"{6 * line_a.hourly_rate:,.2f}".replace(",", "\u202f"))
        self.assertAlmostEqual(contract.total_amount, 6 * line_a.hourly_rate + line_b.planned_amount)

    def test_drop_fields_are_odoo_only(self):
        _contract, line_a, _line_b = self._two_modules()
        for vals in ({"drop_state": "dropped"}, {"hours_taught": 3}):
            with self.assertRaises(AccessError):
                line_a.with_user(self.users["hr"]).write(vals)

    # --- Task 3: lines join the open contract; a printed contract is reprinted ----------

    def _accepted(self, person, modes, modules):
        sheet = self._sheet(person, modes=modes, modules=modules)
        return self._make(sheet), sheet

    def test_later_module_joins_the_open_contract(self):
        person = self._person(name="Joins Open")
        main, _sheet = self._accepted(person, ("classroom",), [self.mod_a])
        main.sudo().state = "documents"
        created, sheet2 = self._accepted(person, ("classroom",), [self.mod_b])
        self.assertFalse(created, "no new contract")
        self.assertEqual(sheet2.line_ids.contract_id, main)
        self.assertEqual(self._contracts(person), main)
        # Once signed, a later module is an HR-06 amendment, as before.
        other = self._person(name="Joins Signed")
        signed, _sheet = self._accepted(other, ("classroom",), [self.mod_a])
        signed.sudo().state = "signed"
        amendment, _sheet = self._accepted(other, ("classroom",), [self.mod_b])
        self.assertEqual((amendment.kind, amendment.parent_id), ("hr06", signed))

    def test_other_kind_joins_an_open_amendment(self):
        person = self._person(name="Open Amendment")
        main, _sheet = self._accepted(person, ("classroom",), [self.mod_a])
        main.sudo().state = "complete"
        amendment, _sheet = self._accepted(person, ("flipped",), [self.mod_flp])
        self.assertEqual((amendment.kind, amendment.parent_id), ("hr06", main))
        amendment.sudo().state = "documents"
        again, sheet3 = self._accepted(person, ("flipped",), [self.mod_flp])
        self.assertFalse(again)
        self.assertEqual(sheet3.line_ids.contract_id, amendment)

    def test_printed_contract_is_regenerated(self):
        person = self._person(name="Reprinted")
        main, _sheet = self._accepted(person, ("classroom",), [self.mod_a])
        main.with_user(self.users["hr"]).action_check()
        main.sudo().state = "complete"
        main.with_user(self.users["hr"]).action_generate()
        main.sudo().state = "convened"
        old_pdf = main.pdf_id
        self._accepted(person, ("classroom",), [self.mod_b])
        self.assertEqual(main.state, "convened")
        self.assertNotEqual(main.pdf_id, old_pdf)
        self.assertTrue(old_pdf.exists(), "the previous print stays as history")
        self.assertIn("Contract regenerated", main.sudo().his_step_ids.mapped("step"))
        self.assertEqual(len(main.line_ids), 2)

    # --- Task 5: Drop button ---------------------------------------------------------

    def _drop(self, line, hours=6.0, reason="Group closed", user="pedagogy"):
        return line.with_user(self.users[user]).action_his_drop(reason, hours)

    def test_programme_head_drops_a_module(self):
        contract, line_a, line_b = self._two_modules(name="Drop Head")
        contract.person_id.sudo().email = "drop.head@example.dz"
        contract.with_user(self.users["hr"]).action_check()
        contract.sudo().state = "complete"
        contract.with_user(self.users["hr"]).action_generate()
        old_pdf = contract.pdf_id
        self._drop(line_a)
        self.assertEqual((line_a.drop_state, line_a.hours_taught), ("dropped", 6))
        self.assertEqual(line_a.dropped_by_id, self.users["pedagogy"])
        self.assertTrue(line_a.dropped_on)
        self.assertIn("Module dropped", contract.sudo().his_step_ids.mapped("step"))
        self.assertNotEqual(contract.pdf_id, old_pdf, "the printed contract follows")
        mails = self.env["mail.mail"].sudo().search([("email_to", "ilike", "drop.head@example.dz")])
        self.assertTrue(mails.filtered(lambda m: self.mod_a.name in m.body_html))
        self.assertFalse(line_b.drop_state)

    def test_drop_needs_a_reason_and_sane_hours(self):
        _contract, line_a, _line_b = self._two_modules(name="Drop Checks")
        for reason, hours in (("  ", 3), ("Closed", -1), ("Closed", line_a.planned_hours + 1)):
            with self.assertRaises(UserError):
                self._drop(line_a, hours=hours, reason=reason)
        self.assertFalse(line_a.drop_state)

    def test_line_is_dropped_once(self):
        _contract, line_a, _line_b = self._two_modules(name="Drop Once")
        self._drop(line_a, hours=4)
        with self.assertRaises(UserError):
            self._drop(line_a, hours=2, user="hr")
        self.assertEqual(line_a.hours_taught, 4)

    def test_drop_refused_once_with_the_director(self):
        contract, line_a, line_b = self._two_modules(name="Drop Late")
        for state in ("signing", "signed"):
            contract.sudo().state = state
            with self.assertRaises(UserError):
                self._drop(line_a)
        contract.sudo().state = "documents"
        with self.assertRaises(AccessError):
            line_a.with_user(self.plain).action_his_drop("No right", 1)
        line_b.sudo().flp_key = "C99-777"
        with self.assertRaises(UserError):
            self._drop(line_b)

    def test_cannot_drop_ones_own_line(self):
        contract, line_a, _line_b = self._two_modules(name="Drop Own")
        contract.person_id.sudo().partner_id = self.users["hr"].partner_id
        with self.assertRaises(UserError):
            self._drop(line_a, user="hr")
        self._drop(line_a, user="pedagogy")
        self.assertEqual(line_a.drop_state, "dropped")

    def test_hours_taught_default(self):
        self.env.company.his_acad_absence_hours = 1.5
        _contract, line_a, _line_b = self._two_modules(name="Drop Default")
        self.assertEqual(line_a._his_hours_taught_default(), 0, "no Registrar row")
        self._attend(line_a, 0.5, 1)
        self.assertEqual(line_a._his_hours_taught_default(), 7.5)
        self._attend(line_a, 1.2, 0)
        self.assertEqual(line_a._his_hours_taught_default(), 18)
        wizard = (
            self.env["his.acad.drop.wizard"]
            .with_user(self.users["pedagogy"])
            .with_context(default_line_id=line_a.id)
            .create({"reason": "Closed"})
        )
        self.assertEqual(wizard.hours_taught, 18)
        wizard.action_confirm()
        self.assertEqual((line_a.drop_state, line_a.hours_taught), ("dropped", 18))

    def test_drop_reopens_the_need(self):
        _contract, line_a, _line_b = self._two_modules(name="Drop Need")
        need = (
            self.env["his.acad.need"]
            .sudo()
            .create({"semester_id": self.semester.id, "faculty_id": self.mi.id, "module_ids": [(6, 0, self.mod_a.ids)]})
        )
        need.state = "covered"
        line_a.sheet_id.sudo().need_id = need
        self._drop(line_a, hours=0)
        self.assertEqual(need.state, "validated")
        self.assertIn("Need reopened", need.sudo().his_step_ids.mapped("step"))

    def test_contract_with_no_taught_line_stays_cancellable(self):
        contract, line_a, line_b = self._two_modules(name="Drop All")
        contract.sudo().state = "documents"
        self._drop(line_a, hours=0)
        self._drop(line_b, hours=0)
        self.assertFalse(contract.print_line_ids)
        self.assertEqual(contract.state, "documents")
        contract.with_user(self.users["hr"]).action_cancel(reason="No module left")
        self.assertEqual(contract.state, "cancelled")

    # --- Task 6: change offers, Replaces, group change, batch guard --------------------

    def _main(self, name, email=None):
        person = self._person(name=name)
        person.sudo().email = email or f"{name.split()[0].lower()}.{name.split()[-1].lower()}@example.dz"
        sheet = self._sheet(person, modes=("classroom",), modules=[self.mod_a])
        contract = self._make(sheet)
        return sheet, contract

    def _change(self, sheet, lines=(), user="pedagogy"):
        action = sheet.with_user(self.users[user]).action_change_modules()
        change = self.env["his.acad.sheet"].browse(action["res_id"])
        if lines:
            change.with_user(self.users["pedagogy"]).write({"line_ids": [(0, 0, vals) for vals in lines]})
        return change

    def _line_vals(self, module, hours=1.5, replaces=None):
        vals = {"module_id": module.id, "mode": "classroom", "hours_lecture": hours, "weeks": 12}
        if replaces:
            vals["replaces_line_id"] = replaces.id
        return vals

    def test_change_modules_opens_one_change_offer(self):
        sheet, _contract = self._main("Change Once")
        change = self._change(sheet)
        self.assertEqual(
            (change.state, change.source, change.changes_id, change.person_id, change.semester_id),
            ("draft", "change", sheet, sheet.person_id, sheet.semester_id),
        )
        self.assertEqual(self._change(sheet, user="hr"), change, "an open change offer is reopened, not doubled")
        draft = self._draft(email="draft.change@example.dz")
        with self.assertRaises(UserError):
            draft.with_user(self.users["pedagogy"]).action_change_modules()
        sheet.sudo().source = "flp"
        with self.assertRaises(UserError):
            sheet.with_user(self.users["pedagogy"]).action_change_modules()
        sheet.sudo().source = "renewal"
        with self.assertRaises(AccessError):
            sheet.with_user(self.plain).action_change_modules()

    def test_accepted_change_adds_to_the_contract(self):
        sheet, contract = self._main("Change Adds")
        change = self._change(sheet, [self._line_vals(self.mod_b)])
        self._send_offer(change, accept=True)
        self.assertTrue(change.offer_number)
        self.assertEqual(change.line_ids.contract_id, contract)
        self.assertEqual(self._contracts(sheet.person_id), contract, "no HR-06 before signing")

    def test_accepted_change_replaces_a_line(self):
        sheet, contract = self._main("Change Replaces")
        old = sheet.line_ids
        change = self._change(sheet, [self._line_vals(self.mod_a, hours=3, replaces=old)])
        self._send_offer(change, accept=True)
        new = change.line_ids
        self.assertEqual((old.drop_state, old.hours_taught), ("replaced", 0))
        self.assertIn(change.offer_number, old.drop_reason)
        self.assertEqual(new.contract_id, contract)
        self.assertEqual(contract.print_line_ids, new)
        self.assertEqual(contract.semester_hours_label, "36")

    def test_declined_change_changes_nothing(self):
        sheet, contract = self._main("Change Declined")
        change = self._change(sheet, [self._line_vals(self.mod_a, hours=3, replaces=sheet.line_ids)])
        self._send_offer(change, accept=False)
        self.assertFalse(sheet.line_ids.drop_state)
        self.assertEqual(contract.line_ids, sheet.line_ids)

    def test_replaces_only_an_open_line_of_the_same_teacher(self):
        sheet, contract = self._main("Change Guard")
        other_sheet, _other = self._main("Other Guard")
        later = self.env["his.academic.semester"].create(
            {"academic_year": "2027-2028", "season": "fall", "date_start": "2027-10-01", "date_end": "2028-02-01"}
        )
        later_sheet = self._sheet(sheet.person_id, modules=[self.mod_b], semester=later)
        self._make(later_sheet)
        flp_sheet = self._sheet(sheet.person_id, modes=("flipped",), modules=[self.mod_flp])
        flp_sheet.sudo().source = "flp"
        flp_sheet.line_ids.sudo().flp_key = "C99-888"
        self._make(flp_sheet)
        dropped = self._sheet(sheet.person_id, modules=[self.mod_b])
        self._make(dropped)
        dropped.line_ids.sudo().write({"drop_state": "dropped", "hours_taught": 0})
        for target in (other_sheet.line_ids, later_sheet.line_ids, flp_sheet.line_ids, dropped.line_ids):
            change = self._change(sheet, [self._line_vals(self.mod_a, hours=3, replaces=target)])
            with self.assertRaises(UserError):
                change.with_user(self.users["pedagogy"]).action_submit()
            change.line_ids.sudo().unlink()
        change = self._change(sheet, [self._line_vals(self.mod_a, hours=3, replaces=sheet.line_ids)])
        change.with_user(self.users["pedagogy"]).action_submit()
        contract.sudo().state = "signing"
        with self.assertRaises(UserError):
            change.with_user(self.users["hr"]).action_submit_validation()

    def test_batch_waits_for_a_pending_change_offer(self):
        sheet, contract = self._main("Change Batch")
        contract.sudo().write({"state": "convened", "teacher_signed_on": "2026-12-01"})
        contract.with_user(self.users["hr"]).action_add_to_batch()
        batch = contract.batch_id
        change = self._change(sheet, [self._line_vals(self.mod_b)])
        with self.env.cr.savepoint() as point:
            # Final review I3: an offer the teacher cannot answer yet never holds the batch.
            batch.with_user(self.users["hr"]).action_send()
            self.assertEqual(contract.state, "signing")
            point.rollback()
        self._send_offer(change)
        with self.assertRaisesRegex(UserError, "Change Batch") as caught:
            batch.with_user(self.users["hr"]).action_send()
        self.assertIn(change.offer_number, str(caught.exception))
        self.assertIn("Take Back", str(caught.exception))
        change.sudo()._his_answer(True)
        self.assertEqual(change.line_ids.contract_id, contract)
        with self.assertRaisesRegex(UserError, "Not signed by hand"):
            batch.with_user(self.users["hr"]).action_send()  # reprinted: the teacher signs the new paper
        contract.with_user(self.users["hr"]).teacher_signed_on = "2026-12-02"
        batch.with_user(self.users["hr"]).action_send()
        self.assertEqual(contract.state, "signing")

    def test_group_change_is_logged(self):
        sheet, contract = self._main("Change Group")
        line = sheet.line_ids
        groups = self.env["his.academic.group"].create(
            [{"name": f"G-CG-{n}", "level": "L1", "semester_id": self.semester.id} for n in (1, 2)]
        )
        line.sudo().group_id = groups[0]
        line.with_user(self.users["pedagogy"]).action_his_change_group(groups[1])
        self.assertEqual(line.group_id, groups[1])
        step = (
            self.env["his.acad.step"]
            .sudo()
            .search([("res_model", "=", line._name), ("res_id", "=", line.id), ("step", "=", "Group changed")])
        )
        self.assertIn("G-CG-1", step.reason)
        self.assertIn("G-CG-2", step.reason)
        contract.person_id.sudo().partner_id = self.users["hr"].partner_id
        with self.assertRaises(UserError):
            line.with_user(self.users["hr"]).action_his_change_group(groups[0])
        contract.sudo().state = "signing"
        with self.assertRaises(UserError):
            line.with_user(self.users["pedagogy"]).action_his_change_group(groups[0])

    # --- Final review fixes --------------------------------------------------------------

    def test_line_names_say_module_group_and_hours(self):
        """Final review I4: "Replaces" lists readable lines."""
        sheet, _contract = self._main("Line Names")
        group = self.env["his.academic.group"].create(
            {"name": "G-LN-1", "level": "L1", "semester_id": self.semester.id}
        )
        sheet.line_ids.sudo().group_id = group
        name = sheet.line_ids.display_name
        for part in (self.mod_a.code, "G-LN-1", "18"):
            self.assertIn(part, name)

    def test_reprint_tells_faculty_affairs(self):
        """Final review I7: a convened contract reprinted after a change is printed and signed again."""
        sheet, contract = self._main("Reprint Told")
        contract.with_user(self.users["hr"]).action_check()
        contract.sudo().state = "complete"
        contract.with_user(self.users["hr"]).action_generate()
        contract.sudo().write({"state": "convened", "teacher_signed_on": "2026-12-01"})
        self._accepted(sheet.person_id, ("classroom",), [self.mod_b])
        self.assertFalse(contract.teacher_signed_on, "the paper signed is no longer the contract")
        self.assertTrue(
            contract.activity_ids.filtered(lambda a: "reprinted" in (a.summary or "")),
            "Faculty Affairs get a to-do to print the new paper",
        )

    def test_reprint_refuses_a_line_without_rate(self):
        """Final review I8: no 0 DA line reaches a printed contract."""
        sheet, contract = self._main("Reprint Rate")
        contract.with_user(self.users["hr"]).action_check()
        contract.sudo().state = "complete"
        contract.with_user(self.users["hr"]).action_generate()
        sheet.person_id.sudo().rang_academique = False  # the grid no longer has a rate for the teacher
        with self.assertRaises(UserError):
            self._accepted(sheet.person_id, ("classroom",), [self.mod_b])

    def test_replacing_a_module_reopens_its_need(self):
        """Final review I9: a swap through Replaces reopens the replaced module's need."""
        sheet, _contract = self._main("Swap Need")
        need = (
            self.env["his.acad.need"]
            .sudo()
            .create({"semester_id": self.semester.id, "faculty_id": self.mi.id, "module_ids": [(6, 0, self.mod_a.ids)]})
        )
        need.state = "covered"
        sheet.sudo().need_id = need
        change = self._change(sheet, [self._line_vals(self.mod_b, replaces=sheet.line_ids)])
        self._send_offer(change, accept=True)
        self.assertEqual(need.state, "validated")

    def test_officer_never_prices_or_answers_own_offer(self):
        """Final review I10: nobody hands over, sends or records the answer of their own offer."""
        person = self._person(name="Own Offer")
        person.sudo().write({"email": "own.offer@example.dz", "partner_id": self.users["hr"].partner_id.id})
        sheet = self._sheet(person)
        sheet.sudo().write({"state": "draft", "source": "renewal"})
        with self.assertRaises(UserError):
            sheet.with_user(self.users["hr"]).action_submit()
        sheet.with_user(self.users["pedagogy"]).action_submit()
        with self.assertRaises(UserError):
            sheet.line_ids.with_user(self.users["hr"]).write({"hourly_rate": 9999, "rate_reason": "Mine"})
        with self.assertRaises(UserError):
            sheet.with_user(self.users["hr"]).action_submit_validation()
        sheet.sudo().state = "sent"
        with self.assertRaises(UserError):
            sheet.with_user(self.users["hr"]).action_record_accept()

    def test_other_company_line_is_out_of_reach(self):
        """Final review (security): the company rule holds on the new buttons."""
        _contract, line_a, _line_b = self._two_modules(name="Other Company")
        other = self.env["res.company"].create({"name": "Other HIS company"})
        line_a.sheet_id.sudo().company_id = other
        line_a.contract_id.sudo().company_id = other
        head = self.users["pedagogy"]
        head.sudo().write({"company_ids": [(4, other.id)]})  # allowed but not active
        with self.assertRaises(AccessError):
            line_a.with_user(head).with_context(allowed_company_ids=[self.env.company.id]).action_his_drop("x", 0)

    def test_drop_refused_on_a_line_a_change_offer_replaces(self):
        """Final review: a drop would be overwritten by the change offer's acceptance."""
        sheet, _contract = self._main("Drop Targeted")
        change = self._change(sheet, [self._line_vals(self.mod_a, hours=3, replaces=sheet.line_ids)])
        with self.assertRaises(UserError):
            sheet.line_ids.with_user(self.users["pedagogy"]).action_his_drop("Closed", 0)
        change.line_ids.sudo().unlink()
        change.with_user(self.users["pedagogy"]).write(
            {"line_ids": [(0, 0, self._line_vals(self.mod_a, hours=v, replaces=sheet.line_ids)) for v in (2, 3)]}
        )
        with self.assertRaises(UserError):
            change.with_user(self.users["pedagogy"]).action_submit()

    def test_file_complete_asks_to_print(self):
        """Final review: the file complete to-do says what comes next now (print, then convene)."""
        _sheet, contract = self._main("Complete Todo")
        contract.sudo().state = "documents"
        no_piece = self.env["his.hr.document.type"]
        with patch.object(type(contract), "_his_missing_pieces", lambda self: no_piece):
            contract.sudo()._his_check_complete()
        self.assertEqual(contract.state, "complete")
        self.assertTrue(contract.activity_ids.filtered(lambda a: "generate the contract" in (a.summary or "")))

    def test_dropped_course_is_unassigned(self):
        """Final review I2: a dropped module's class shows as unassigned again."""
        sheet, _contract = self._main("Course Drop")
        group = self.env["his.academic.group"].create(
            {"name": "G-CD-1", "level": "L1", "semester_id": self.semester.id}
        )
        sheet.line_ids.sudo().group_id = group
        course = self.env["his.academic.course"].create(
            {"semester_id": self.semester.id, "group_id": group.id, "module_id": self.mod_a.id, "mode": "classroom"}
        )
        self.assertIn(course.id, course._his_covered_ids())
        sheet.line_ids.with_user(self.users["pedagogy"]).action_his_drop("Closed", 0)
        self.assertNotIn(course.id, course._his_covered_ids())

    def test_in_progress_list_leaves_signed_contracts_out(self):
        """Final review I6: copies and handover are optional, a signed contract is not to-do."""
        from odoo.tools.safe_eval import safe_eval

        arch = self.env.ref("his_hr_academic.his_acad_contract_view_search").arch
        domain = safe_eval(re.search(r'name="open"[^>]*domain="([^"]+)"', arch).group(1).replace("&apos;", "'"))
        _sheet, contract = self._main("Signed List")
        Contract = self.env["his.acad.contract"].sudo()
        for state, listed in (("documents", True), ("signed", False), ("handed", False), ("cancelled", False)):
            contract.state = state
            self.assertEqual(bool(Contract.search([*domain, ("id", "=", contract.id)])), listed, state)

    # --- Follow-ups of PR #161 (spec 2026-12-17-teacher-module-changes-followups) -----

    def _generated(self, contract):
        contract.with_user(self.users["hr"]).action_check()
        contract.sudo().state = "complete"
        contract.with_user(self.users["hr"]).action_generate()
        return contract.pdf_id

    def test_offer_again_copies_current_teaching(self):
        sheet, contract = self._main("Again Current")
        old = sheet.line_ids
        adds = self._send_offer(self._change(sheet, [self._line_vals(self.mod_b)]), accept=True)
        swap = self._send_offer(self._change(sheet, [self._line_vals(self.mod_a, hours=3, replaces=old)]), accept=True)
        contract.with_user(self.users["hr"]).action_cancel(reason="Teacher left")
        for offer in (sheet, adds, swap):
            self.assertTrue(offer.can_offer_again, offer.name)
        action = sheet.with_user(self.users["hr"]).action_offer_again()
        new = self.env["his.acad.sheet"].browse(action["res_id"])
        self.assertEqual(
            sorted((line.module_id.id, line.hours_lecture) for line in new.line_ids),
            sorted([(self.mod_a.id, 3), (self.mod_b.id, 1.5)]),
            "the teaching in force: the change lines, not the replaced line",
        )
        for offer in (sheet, adds, swap):
            offer.invalidate_recordset()
            self.assertEqual(offer.replaced_by_id, new, offer.name)
            self.assertFalse(offer.can_offer_again, offer.name)

    def test_offer_again_leaves_dropped_lines_out(self):
        contract, line_a, line_b = self._two_modules(name="Again Dropped")
        self._drop(line_a, hours=4)
        contract.with_user(self.users["hr"]).action_cancel(reason="Teacher left")
        action = line_b.sheet_id.with_user(self.users["hr"]).action_offer_again()
        new = self.env["his.acad.sheet"].browse(action["res_id"])
        self.assertEqual(new.line_ids.module_id, self.mod_b)

    def test_change_offer_refused_once_the_contract_is_cancelled(self):
        sheet, contract = self._main("Change Cancelled")
        change = self._change(sheet, [self._line_vals(self.mod_b)])
        contract.with_user(self.users["hr"]).action_cancel(reason="Teacher left")
        with self.assertRaisesRegex(UserError, "Prepare a New Offer"):
            change.with_user(self.users["pedagogy"]).action_submit()

    def test_cancel_waits_for_a_sent_change_offer(self):
        sheet, contract = self._main("Cancel Waits")
        change = self._send_offer(self._change(sheet, [self._line_vals(self.mod_b)]))
        with self.assertRaisesRegex(UserError, re.escape(change.offer_number)):
            contract.with_user(self.users["hr"]).action_cancel(reason="Teacher left")
        change.sudo()._his_answer(False)
        contract.with_user(self.users["hr"]).action_cancel(reason="Teacher left")
        self.assertEqual(contract.state, "cancelled")

    def test_replacing_line_keeps_an_exception_rate(self):
        sheet, _contract = self._main("Rate Same")
        old = sheet.line_ids.sudo()
        rate = old.grid_rate + 500
        old.write({"hourly_rate": rate, "rate_reason": "Senior teacher"})
        change = self._change(sheet, [self._line_vals(self.mod_a, hours=3, replaces=old)])
        change.with_user(self.users["pedagogy"]).action_submit()
        new = change.line_ids.sudo()
        self.assertEqual(new.hourly_rate, rate)
        self.assertIn("Senior teacher", new.rate_reason)
        # Another module starts at the grid: the exception was for the module replaced.
        other, _contract = self._main("Rate Other")
        other.line_ids.sudo().write({"hourly_rate": rate, "rate_reason": "Senior teacher"})
        swap = self._change(other, [self._line_vals(self.mod_b, hours=3, replaces=other.line_ids)])
        swap.with_user(self.users["pedagogy"]).action_submit()
        line = swap.line_ids.sudo()
        self.assertEqual(line.hourly_rate, line.grid_rate)
        self.assertFalse(line.rate_reason)

    def test_line_effective_figures(self):
        person = self._person(name="Effective Figures")
        sheet = self._sheet(person, modes=("classroom",) * 3, modules=[self.mod_a, self.mod_b, self.mod_a])
        contract = self._make(sheet)
        open_line, dropped, replaced = contract.line_ids.sorted("id")
        dropped.sudo().write({"drop_state": "dropped", "hours_taught": 6})
        replaced.sudo().write({"drop_state": "replaced", "hours_taught": 0})
        self.assertEqual([line.effective_hours for line in (open_line, dropped, replaced)], [18, 6, 0])
        self.assertAlmostEqual(open_line.effective_amount, open_line.planned_amount)
        self.assertAlmostEqual(dropped.effective_amount, 6 * dropped.hourly_rate)
        self.assertEqual(replaced.effective_amount, 0)
        self.assertAlmostEqual(sum(contract.line_ids.mapped("effective_amount")), contract.total_amount)

    def test_annex_label_follows_printed_lines(self):
        person = self._person(name="Annex Drop")
        contract = self._make(self._sheet(person, modes=("flipped",), modules=[self.mod_flp]))
        self.assertEqual(contract.annex_label, "الملحق 01")
        contract.line_ids.sudo().write({"drop_state": "dropped", "hours_taught": 0})
        contract.invalidate_recordset()
        self.assertEqual(contract.annex_label, "")

    def _drop_mails(self, module):
        # The subject is in the teacher's language; the module name is in every one.
        return self.env["mail.mail"].sudo().search([("subject", "like", module.name)])

    def test_drop_mail_falls_back_to_the_application_email(self):
        contract, line_a, _line_b = self._two_modules(name="Drop Fallback")
        contract.person_id.sudo().email = False
        line_a.sheet_id.sudo().applicant_id = self._pool_applicant("drop.fallback@example.dz", modules=self.mod_a)
        before = self._drop_mails(self.mod_a)
        self._drop(line_a)
        mail = self._drop_mails(self.mod_a) - before
        self.assertEqual(len(mail), 1)
        self.assertIn("drop.fallback@example.dz", mail.email_to)
        self.assertFalse(mail.model, "the line has no mail thread")

    def test_drop_without_address_says_so(self):
        contract, line_a, _line_b = self._two_modules(name="Drop Nowhere")
        contract.person_id.sudo().email = False
        before = self._drop_mails(self.mod_a)
        self._drop(line_a)
        self.assertEqual(self._drop_mails(self.mod_a), before)
        steps = (
            self.env["his.acad.step"]
            .sudo()
            .search([("res_model", "=", "his.acad.sheet.line"), ("res_id", "=", line_a.id)])
        )
        self.assertIn("Teacher not told: no email address", steps.mapped("step"))

    def test_contract_with_every_line_dropped_renders(self):
        contract, line_a, line_b = self._two_modules(name="All Dropped")
        old_pdf = self._generated(contract)
        self._drop(line_a, hours=0)
        self._drop(line_b, hours=0)
        self.assertNotEqual(contract.pdf_id, old_pdf)
        self.assertEqual(contract.print_line_ids, line_a.browse())

    def test_send_refused_when_the_replaced_line_was_dropped(self):
        sheet, _contract = self._main("Send Dropped")
        change = self._change(sheet, [self._line_vals(self.mod_a, hours=3, replaces=sheet.line_ids)])
        change.with_user(self.users["pedagogy"]).action_submit()
        sheet.line_ids.sudo().write({"drop_state": "dropped", "hours_taught": 0})
        with self.assertRaises(UserError):
            change.with_user(self.users["hr"]).action_submit_validation()

    # --- Final review of the follow-ups ------------------------------------------------

    def test_offer_again_from_a_change_offer_marks_every_offer(self):
        """Final review I2a/M2: started from the latest change offer, the new offer is whole, is
        not a change offer, and the first offer (whose only line was replaced) loses its button."""
        sheet, contract = self._main("Again From Change")
        old = sheet.line_ids
        self._send_offer(self._change(sheet, [self._line_vals(self.mod_b)]), accept=True)
        swap = self._send_offer(self._change(sheet, [self._line_vals(self.mod_a, hours=3, replaces=old)]), accept=True)
        contract.with_user(self.users["hr"]).action_cancel(reason="Teacher left")
        action = swap.with_user(self.users["hr"]).action_offer_again()
        new = self.env["his.acad.sheet"].browse(action["res_id"])
        self.assertEqual(len(new.line_ids), 2)
        self.assertEqual((new.source, new.need_id), (sheet.source, sheet.need_id))
        sheet.invalidate_recordset()
        self.assertEqual(sheet.replaced_by_id, new)
        self.assertFalse(sheet.can_offer_again)

    def test_offer_again_follows_the_amendment_both_ways(self):
        """Final review I2b: a change line on an HR-06 amendment; from the change offer, the main
        contract's modules come too, and the first offer loses its button."""
        sheet, contract = self._main("Again Amendment")
        flipped = {**self._line_vals(self.mod_flp), "mode": "flipped"}
        change = self._send_offer(self._change(sheet, [flipped]), accept=True)
        amendment = change.line_ids.contract_id
        self.assertEqual((amendment.kind, amendment.parent_id), ("hr06", contract))
        contract.with_user(self.users["hr"]).action_cancel(reason="Teacher left")
        action = change.with_user(self.users["hr"]).action_offer_again()
        new = self.env["his.acad.sheet"].browse(action["res_id"])
        self.assertEqual(new.line_ids.module_id, self.mod_a | self.mod_flp)
        sheet.invalidate_recordset()
        self.assertEqual(sheet.replaced_by_id, new)
        self.assertFalse(sheet.can_offer_again)

    def test_change_offer_reopened_from_the_new_offer(self):
        """Final review I3: a draft change offer left by a cancel follows the offer it is reopened from."""
        sheet, contract = self._main("Reopened Change")
        pending = self._change(sheet, [self._line_vals(self.mod_b)])
        contract.with_user(self.users["hr"]).action_cancel(reason="Teacher left")
        action = sheet.with_user(self.users["hr"]).action_offer_again()
        new = self._send_offer(self.env["his.acad.sheet"].browse(action["res_id"]), accept=True)
        self.assertEqual(self._change(new), pending)
        self.assertEqual(pending.changes_id, new)
        pending.with_user(self.users["pedagogy"]).action_submit()
        self.assertEqual(pending.state, "priced")
