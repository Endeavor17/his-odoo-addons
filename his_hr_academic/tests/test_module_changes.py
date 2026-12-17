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
