# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import HisFinanceCase


@tagged("post_install", "-at_install")
class TestSupplierReserve(HisFinanceCase):
    def setUp(self):
        super().setUp()
        self.supplier = self.env["res.partner"].create({"name": "SARL Reserve Test", "is_company": True})
        self.supplier.with_user(self.finance).his_documents_exempt = True  # isolate the reservations

    def _reserve(self, text="RIB copy unreadable"):
        return (
            self.env["his.supplier.reserve"]
            .with_user(self.finance)
            .create({"partner_id": self.supplier.id, "description": text})
        )

    def test_open_reserve_blocks_validation(self):
        self._reserve()
        with self.assertRaisesRegex(ValidationError, "RIB copy unreadable"):
            self.supplier.with_user(self.finance2).his_supplier_status = "validated"

    def test_lifted_reserves_allow_validation(self):
        reserve = self._reserve()
        reserve.with_user(self.finance).lift_note = "New RIB received"
        reserve.with_user(self.finance).action_lift()
        self.assertEqual(reserve.state, "lifted")
        self.assertEqual(reserve.lifted_by_id, self.finance)
        self.supplier.with_user(self.finance2).his_supplier_status = "validated"
        self.assertEqual(self.supplier.his_supplier_status, "validated")

    def test_lift_needs_a_note(self):
        reserve = self._reserve()
        with self.assertRaises(UserError):
            reserve.with_user(self.finance).action_lift()

    def test_buyer_cannot_lift(self):
        reserve = self._reserve()
        with self.assertRaises(AccessError):
            reserve.with_user(self.officer).write({"lift_note": "x"})

    def test_buyer_reads_reserves(self):
        reserve = self._reserve()
        self.assertEqual(reserve.with_user(self.officer).description, "RIB copy unreadable")

    def test_reserve_history_is_kept(self):
        reserve = self._reserve()
        with self.assertRaises(AccessError):
            reserve.with_user(self.finance).unlink()
