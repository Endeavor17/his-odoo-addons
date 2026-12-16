# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.addons.his_access_base.tests.common import before_the_pairs
from odoo.exceptions import AccessError, UserError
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
        self._send(order)
        self.officer.group_ids |= self.env.ref("his_purchase_finance.group_finance")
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
        with before_the_pairs():
            self.finance2.group_ids |= self.env.ref("stock.group_stock_user")
        with self.assertRaisesRegex(UserError, "Finance does not validate receipts"):
            self._receive_as(order, self.finance2)

    def test_receiver_cannot_check_bill(self):
        order = self._confirmed()
        self._receive_as(order, self.storekeeper)
        # the storekeeper later joins Finance: still not on the file they received
        with before_the_pairs():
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

    def test_validator_cannot_release_an_unlinked_bill(self):
        order = self._received_order()  # confirmed by self.finance, supplier A
        bill = self._bill_without_order()  # supplier A, on hold
        with self.assertRaisesRegex(UserError, BLOCKED):
            bill.with_user(self.finance)._his_decide("release", "Toner delivery")
        bill.with_user(self.finance2)._his_decide("release", "Rent")
        # A line linked to another purchase does not hide the open order.
        other_order = self._received_order()
        other_order.sudo().his_step_ids.filtered(lambda step: step.user_id == self.finance).unlink()
        disguised = self._bill(other_order, price=9500, post=False)
        disguised.invoice_line_ids.product_id = self.tomatoes
        disguised.action_post()
        with self.assertRaisesRegex(UserError, BLOCKED):
            disguised.with_user(self.finance)._his_decide("release", "Agreed")
        disguised.with_user(self.finance2).button_cancel()
        # A bill on its own order is judged on that order alone.
        own = self._bill(other_order, price=9500)
        own.with_user(self.finance)._his_decide("release", "Agreed")
        self.assertEqual(own.his_check_state, "validated")
        self._bill(order)  # the order is invoiced: nothing left to hide
        other = self._bill_without_order()
        other.with_user(self.finance)._his_decide("release", "Rent")
        self.assertEqual(other.his_check_state, "validated")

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
        self._send(order)
        self.officer.group_ids |= self.env.ref("his_purchase_finance.group_finance")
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

    def test_finance_is_not_purchasing(self):
        request = self._request()
        request.with_user(self.requester).action_submit()
        with self.assertRaises(AccessError):
            request.with_user(self.finance).action_approve()
        with self.assertRaises(UserError):
            request.line_ids.with_user(self.finance).product_qty = 50
        self.assertNotIn(self.finance, self.env["his.purchase.step"]._his_users_for("request_approved"))
        order = self._offer()
        self._attach(order, "devis.pdf")
        with self.assertRaisesRegex(UserError, "Finance does not prepare"):
            order.with_user(self.finance).action_his_send_to_finance()

    def test_number_and_trust_in_one_write(self):
        bank = (
            self.env["res.partner.bank"]
            .with_user(self.finance)
            .create({"acc_number": "00799999000123456789", "partner_id": self.supplier_a.id})
        )
        with self.assertRaisesRegex(UserError, BLOCKED):
            bank.with_user(self.finance2).write({"acc_number": "00799999000999999999", "allow_out_payment": True})
        bank.with_user(self.finance2).write({"acc_number": bank.acc_number, "allow_out_payment": True})
        self.assertTrue(bank.allow_out_payment)

    def test_rules_follow_the_company_of_the_file(self):
        """Changer de societe active n'ouvre pas les regles du dossier."""
        other = self.env["res.company"].create({"name": "Other company", "his_finance_confirms": False})
        (self.finance | self.officer).company_ids |= other
        order = self._confirmed()
        self._receive(order)
        bill = self._bill(order, post=False)
        switched = {"allowed_company_ids": [other.id, self.company.id]}
        with self.assertRaisesRegex(UserError, BLOCKED):
            bill.with_user(self.finance).with_context(**switched).action_post()
        # a supplier and its bank account belong to no company: any of the user's companies counts
        partner = self.env["res.partner"].with_user(self.finance).create({"name": "New Supplier", "supplier_rank": 1})
        partner.with_user(self.finance).his_documents_exempt = True
        with self.assertRaisesRegex(UserError, BLOCKED):
            partner.with_user(self.finance).with_context(**switched).his_supplier_status = "validated"

    def test_account_moved_to_a_supplier_is_not_trusted_at_once(self):
        contact = self.env["hr.employee"].create({"name": "Omar", "user_id": self.storekeeper.id}).work_contact_id
        bank = (
            self.env["res.partner.bank"]
            .with_user(self.finance)
            .create({"acc_number": "00799999000555555555", "partner_id": contact.id})
        )
        with self.assertRaisesRegex(UserError, BLOCKED):
            bank.with_user(self.finance).write({"partner_id": self.supplier_a.id, "allow_out_payment": True})

    def test_supplier_is_not_created_validated_by_a_context_default(self):
        Partner = self.env["res.partner"].with_user(self.manager)
        for key in ("his_supplier_status", "his_documents_exempt"):
            value = "validated" if key == "his_supplier_status" else True
            with self.subTest(key), self.assertRaises(UserError), self.cr.savepoint():
                Partner.with_context(**{f"default_{key}": value}).create({"name": "Ghost", "is_company": True})

    def test_director_in_finance_still_sees_the_approval(self):
        request = self._request()
        self.assertFalse(request.with_user(self.finance).his_is_purchasing)
        with before_the_pairs():
            self.director.group_ids |= self.env.ref("his_purchase_finance.group_finance")
        self.assertTrue(request.with_user(self.director).his_is_purchasing)

    def test_creator_does_not_validate_by_a_context_default(self):
        Partner = self.env["res.partner"].with_user(self.finance)
        defaults = {"default_his_supplier_status": "validated", "default_his_documents_exempt": True}
        with self.assertRaisesRegex(UserError, BLOCKED):
            Partner.with_context(**defaults).create({"name": "Ghost", "is_company": True})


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
