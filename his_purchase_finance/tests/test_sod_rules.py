# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import HisFinanceCase
from .test_service_done import TestServiceDone

BLOCKED = "another person must do"


@tagged("post_install", "-at_install")
class TestSodRules(HisFinanceCase):
    def _steps(self, record, step):
        return self.env["his.purchase.step"]._his_file_steps(record).filtered(lambda s: s.step == step)

    def _receive_as(self, order, user):
        picking = order.picking_ids.filtered(lambda p: p.state not in ("done", "cancel"))
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
        picking.with_user(user).button_validate()

    def test_steps_are_logged_along_the_file(self):
        order = self._confirmed()
        self._receive_as(order, self.storekeeper)
        bill = self._bill(order)
        self.assertEqual(self._steps(order, "request_approved").user_id, self.officer)
        self.assertEqual(self._steps(order, "order_created").user_id, self.officer)
        self.assertEqual(self._steps(order, "order_validated").user_id, self.finance)
        self.assertEqual(self._steps(order, "receipt_validated").user_id, self.storekeeper)
        self.assertEqual(self._steps(bill, "bill_checked").user_id, self.finance2)

    def test_sender_cannot_confirm(self):
        order = self._offer()
        self.officer.group_ids |= self.env.ref("his_purchase_finance.group_finance")
        self._send(order)
        with self.assertRaisesRegex(UserError, BLOCKED):
            order.with_user(self.officer).button_confirm()

    def test_confirmer_cannot_check_bill(self):
        order = self._confirmed()
        self._receive(order)
        bill = self._bill(order, post=False)
        with self.assertRaisesRegex(UserError, BLOCKED):
            bill.with_user(self.finance).action_post()

    def test_creator_cannot_receive(self):
        order = self._confirmed()
        self.officer.group_ids |= self.env.ref("stock.group_stock_user")
        with self.assertRaisesRegex(UserError, BLOCKED):
            self._receive_as(order, self.officer)

    def test_finance_cannot_validate_receipt(self):
        order = self._confirmed()
        self.finance2.group_ids |= self.env.ref("stock.group_stock_user")
        with self.assertRaisesRegex(UserError, "Finance does not validate receipts"):
            self._receive_as(order, self.finance2)

    def test_receiver_cannot_check_bill(self):
        order = self._confirmed()
        self._receive_as(order, self.storekeeper)
        # the storekeeper later joins Finance: still not on the file they received
        self.storekeeper.group_ids |= self.env.ref("his_purchase_finance.group_finance")
        bill = self._bill(order, post=False)
        with self.assertRaisesRegex(UserError, BLOCKED):
            bill.with_user(self.storekeeper).action_post()

    def test_release_counts_as_check(self):
        order = self._confirmed()
        self._receive(order)
        bill = self._bill(order, price=9100)  # held: price differs
        with self.assertRaisesRegex(UserError, BLOCKED):
            bill.with_user(self.finance)._his_decide("release", "Agreed with the supplier")
        bill.with_user(self.finance2)._his_decide("release", "Agreed with the supplier")
        line = self._steps(bill, "bill_checked")
        self.assertEqual((line.user_id, line.decision), (self.finance2, "released"))

    def test_supplier_creator_cannot_validate(self):
        partner = self.env["res.partner"].with_user(self.finance).create({"name": "New Supplier", "supplier_rank": 1})
        partner.with_user(self.finance).his_documents_exempt = True
        with self.assertRaisesRegex(UserError, BLOCKED):
            partner.with_user(self.finance).his_supplier_status = "validated"
        partner.with_user(self.finance2).his_supplier_status = "validated"
        self.assertEqual(partner.his_supplier_status, "validated")

    def test_bank_creator_cannot_trust(self):
        bank = (
            self.env["res.partner.bank"]
            .with_user(self.finance)
            .create({"acc_number": "00799999000123456789", "partner_id": self.supplier_a.id})
        )
        with self.assertRaisesRegex(UserError, BLOCKED):
            bank.with_user(self.finance).allow_out_payment = True
        bank.with_user(self.finance2).allow_out_payment = True
        self.assertTrue(bank.allow_out_payment)

    def test_buyer_approves_and_orders(self):
        order = self._offer()
        self._send(order)  # the officer approved the request and sends the order
        self.assertEqual(self._steps(order, "order_created").user_id, self.officer)

    def test_block_message_names_who_can_act(self):
        order = self._confirmed()
        self._receive(order)
        bill = self._bill(order, post=False)
        with self.assertRaisesRegex(UserError, self.finance2.name):
            bill.with_user(self.finance).action_post()

    def test_switch_off_no_block(self):
        self.company.his_finance_confirms = False
        order = self._offer()
        order.with_user(self.finance).button_confirm()
        if order.state == "to approve":
            order.with_user(self.manager).button_approve()
        self._receive(order)
        bill = self._bill(order, post=False)
        bill.with_user(self.finance).action_post()
        self.assertEqual(bill.state, "posted")

    def test_check_again_logs_check(self):
        order = self._confirmed()
        bill = self._bill(order)  # nothing received yet: on hold
        self.assertEqual(bill.his_check_state, "reserve")
        self._receive(order)
        with self.assertRaisesRegex(UserError, BLOCKED):
            bill.with_user(self.finance).action_his_check_again()
        bill.with_user(self.finance2).action_his_check_again()
        self.assertEqual(bill.his_check_state, "validated")
        self.assertEqual(self._steps(bill, "bill_checked").user_id, self.finance2)

    def test_confirmer_may_refuse_bill(self):
        order = self._confirmed()
        self._receive(order)
        bill = self._bill(order, price=9100)
        bill.with_user(self.finance)._his_decide("refuse", "Duplicate of BILL/0012.")
        self.assertEqual(bill.his_check_state, "refused")

    def test_blocked_people_are_not_named(self):
        order = self._offer()
        self.officer.group_ids |= self.env.ref("his_purchase_finance.group_finance")
        self._send(order)
        order.with_user(self.finance).button_confirm()
        self._receive(order)
        bill = self._bill(order, post=False)
        with self.assertRaises(UserError) as caught:
            bill.with_user(self.finance).action_post()
        self.assertIn(self.finance2.name, str(caught.exception))
        self.assertNotIn(self.officer.name, str(caught.exception))  # created the order: blocked too

    def test_bank_editor_cannot_retrust(self):
        bank = (
            self.env["res.partner.bank"]
            .with_user(self.finance)
            .create({"acc_number": "00799999000123456789", "partner_id": self.supplier_a.id})
        )
        bank.with_user(self.finance2).allow_out_payment = True
        bank.with_user(self.finance2).allow_out_payment = False
        bank.with_user(self.finance2).acc_number = "00799999000999999999"
        with self.assertRaisesRegex(UserError, BLOCKED):
            bank.with_user(self.finance2).allow_out_payment = True
        bank.with_user(self.finance).allow_out_payment = True
        self.assertTrue(bank.allow_out_payment)

    def test_employee_bank_not_ruled(self):
        contact = (
            self.storekeeper.employee_ids[:1].work_contact_id
            or self.env["hr.employee"]
            .create({"name": "Omar Storekeeper", "user_id": self.storekeeper.id})
            .work_contact_id
        )
        bank = (
            self.env["res.partner.bank"]
            .with_user(self.finance)
            .create({"acc_number": "00799999000555555555", "partner_id": contact.id})
        )
        bank.with_user(self.finance).allow_out_payment = True
        self.assertTrue(bank.allow_out_payment)
        self.assertFalse(self._bank_steps(bank))

    def _bank_steps(self, bank):
        return self.env["his.purchase.step"].sudo().search([("bank_id", "=", bank.id)])


@tagged("post_install", "-at_install")
class TestSodService(TestServiceDone):
    def test_service_recheck_logs_no_check(self):
        order, _request = self._service_order()
        bill = self._bill(order)  # service not confirmed yet: on hold
        self.assertEqual(bill.his_check_state, "reserve")
        self._certify(self.requester, order.ids)
        self.assertEqual(bill.his_check_state, "validated")
        steps = self.env["his.purchase.step"]._his_file_steps(order)
        self.assertEqual(steps.filtered(lambda s: s.step == "service_done").user_id, self.requester)
        self.assertFalse(steps.filtered(lambda s: s.step == "bill_checked"))

    def test_who_can_confirm_service_comes_from_the_order(self):
        order, _request = self._service_order()
        users = self.env["his.purchase.step"]._his_users_for("service_done", order)
        self.assertIn(self.requester, users)
        self.assertIn(self.head, users)  # manager of the requesting department
        self.assertNotIn(self.cook, users)  # a requester, but not on this order
