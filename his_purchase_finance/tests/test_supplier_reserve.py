# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields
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

    def test_reserve_on_validated_supplier_puts_it_on_reserve(self):
        self.supplier.with_user(self.finance2).his_supplier_status = "validated"
        self._reserve()
        self.assertEqual(self.supplier.his_supplier_status, "reserve")
        self.assertTrue(self.supplier._his_supplier_blockers())

    def test_lift_fields_only_through_the_lift(self):
        reserve = self._reserve()
        for vals in (
            {"lifted_on": fields.Datetime.now()},
            {"lifted_by_id": self.finance.id},
            {"raised_by_id": self.finance2.id},
            {"partner_id": self.supplier_a.id},
            {"state": "lifted"},
        ):
            with self.assertRaises(UserError, msg=vals):
                reserve.with_user(self.finance).write(vals)
        with self.assertRaises(UserError):
            self.env["his.supplier.reserve"].with_user(self.finance).create(
                {"partner_id": self.supplier.id, "description": "x", "lifted_on": fields.Datetime.now()}
            )
        self.assertEqual(reserve.state, "open")

    def test_lifted_reservation_is_frozen(self):
        reserve = self._reserve()
        reserve.with_user(self.finance).lift_note = "New RIB received"
        reserve.with_user(self.finance).action_lift()
        with self.assertRaises(UserError):
            reserve.with_user(self.finance).description = "Something else"
        with self.assertRaises(UserError):
            reserve.with_user(self.finance2).action_lift()
        self.assertEqual(reserve.lifted_by_id, self.finance)

    def test_buyer_cannot_call_lift(self):
        reserve = self._reserve()
        reserve.with_user(self.finance).lift_note = "New RIB received"
        with self.assertRaises(AccessError):
            reserve.with_user(self.officer).action_lift()

    def test_raise_is_posted_on_supplier(self):
        self._reserve()
        self.assertIn("RIB copy unreadable", self.supplier.message_ids[0].body)
