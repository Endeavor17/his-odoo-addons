from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisAcadCase
from .test_offer import OfferMixin


@tagged("post_install", "-at_install")
class TestModuleChanges(OfferMixin, HisAcadCase):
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
