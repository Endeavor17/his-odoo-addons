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
        contract, line_a, _line_b = self._two_modules(name="Drop Need")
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
