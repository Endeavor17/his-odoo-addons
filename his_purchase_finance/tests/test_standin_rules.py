# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
from datetime import timedelta

from odoo import fields
from odoo.addons.his_access_base.tests.common import before_the_pairs
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import HisFinanceCase

DESIGNATION = base64.b64encode(b"%PDF designation")


@tagged("post_install", "-at_install")
class TestStandinRules(HisFinanceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        head_role = cls.env["his.role"].create(
            {
                "name": "Finance Head (test)",
                "group_ids": [(6, 0, cls.env.ref("his_purchase_finance.group_finance_head").ids)],
            }
        )
        cls.head_job = cls.env["hr.job"].create({"name": "Head of Finance (test)", "role_ids": [(6, 0, head_role.ids)]})
        cls.env["hr.employee"].create(
            {"name": "Head of Finance", "user_id": cls.finance_head.id, "job_id": cls.head_job.id}
        )
        cls.env["hr.employee"].create({"name": "Rania Accountant", "user_id": cls.finance2.id})

    def _standin(self, holder, standin):
        today = fields.Date.today()
        return self.env["his.standin"].create(
            {
                "holder_id": holder.id,
                "standin_id": standin.id,
                "date_from": today,
                "date_to": today,
                "designation": DESIGNATION,
                "designation_name": "designation.pdf",
            }
        )

    def _released_bill(self):
        bill = self._bill_without_order()
        bill.with_user(self.finance2)._his_decide("release", "Monthly rent")
        return bill

    def test_standin_logged_on_step(self):
        self._standin(self.finance_head, self.officer).action_activate()
        bill = self._released_bill()
        self._register(bill, user=self.officer).action_create_payments()
        line = self.env["his.purchase.step"]._his_file_steps(bill).filtered(lambda s: s.step == "payment_posted")
        self.assertEqual(line.user_id, self.officer)
        self.assertEqual(line.standin_for_id, self.finance_head)
        self.assertTrue(line.standin_id)

    def test_own_right_is_not_a_standin_step(self):
        self._standin(self.finance_head, self.officer).action_activate()
        order = self._offer()
        self._send(order)  # the officer sends with his own Purchase right
        line = self.env["his.purchase.step"]._his_file_steps(order).filtered(lambda s: s.step == "order_created")
        self.assertFalse(line.standin_id)

    def test_standin_cannot_do_two_steps(self):
        order = self._confirmed()  # the officer created it
        self._receive(order)
        bill = self._bill(order)
        self._standin(self.finance_head, self.officer).action_activate()
        with self.assertRaisesRegex(UserError, "stand-in"):
            self._register(bill, user=self.officer).action_create_payments()

    def test_finance_never_stands_in_for_purchasing(self):
        buyer_role = self.env["his.role"].create(
            {"name": "Buyer (test)", "group_ids": [(6, 0, self.env.ref("purchase.group_purchase_user").ids)]}
        )
        self.officer_job.role_ids = buyer_role
        with self.assertRaisesRegex(ValidationError, "Finance never stands in for Purchasing"):
            self._standin(self.officer, self.finance2)

    def test_filter_done_by_standins(self):
        self._standin(self.finance_head, self.officer).action_activate()
        bill = self._released_bill()
        self._register(bill, user=self.officer).action_create_payments()
        found = self.env["his.purchase.step"].search([("standin_id", "!=", False), ("move_id", "=", bill.id)])
        self.assertEqual(found.step, "payment_posted")

    def _job(self, user, name, group_xmlid):
        role = self.env["his.role"].create({"name": name, "group_ids": [(6, 0, self.env.ref(group_xmlid).ids)]})
        job = self.env["hr.job"].create({"name": name, "role_ids": [(6, 0, role.ids)]})
        employee = user.employee_ids[:1] or self.env["hr.employee"].create({"name": user.name, "user_id": user.id})
        employee.job_id = job
        return job

    def _cash(self):
        return self.env["account.journal"].search(
            [("type", "=", "cash"), ("company_id", "=", self.company.id)], limit=1
        )

    def test_director_standing_in_for_finance_head_does_not_approve_in_one_click(self):
        self.env["hr.employee"].create({"name": "Leila Director", "user_id": self.director.id})
        self._standin(self.finance_head, self.director).action_activate()
        order = self._offer(price=100_000)  # 2 x 100,000: the Director approves the quote
        self._send(order)
        order.with_user(self.director).button_confirm()
        self.assertEqual(order.state, "to approve")
        with self.assertRaises(UserError):
            order.with_user(self.director).button_approve()

    def test_finance_never_stands_in_for_the_executive_director(self):
        self._job(self.director, "Executive Director (test)", "his_purchase.group_purchase_director")
        with self.assertRaisesRegex(ValidationError, "Finance never stands in for Purchasing"):
            self._standin(self.director, self.finance2)

    def test_finance_may_stand_in_for_finance_head(self):
        self._standin(self.finance_head, self.finance2).action_activate()  # Finance Head implies Purchase User

    def test_finance_check_on_holder_change(self):
        buyer_job = self._job(self.manager, "Buyer (test)", "purchase.group_purchase_user")
        self.assertTrue(buyer_job)
        record = self._standin(self.finance_head, self.finance2)
        with self.assertRaisesRegex(ValidationError, "Finance never stands in for Purchasing"):
            record.holder_id = self.manager

    def test_finance_check_at_activation(self):
        self._job(self.manager, "Buyer (test)", "purchase.group_purchase_user")
        record = self._standin(self.manager, self.storekeeper)
        with before_the_pairs():
            self.storekeeper.group_ids = [(4, self.env.ref("his_purchase_finance.group_finance").id)]
        with self.assertRaisesRegex(UserError, "Finance never stands in for Purchasing"):
            record.action_activate()

    def test_standin_cannot_cosign_own_order(self):
        self._job(self.director, "Executive Director (test)", "his_purchase.group_purchase_director")
        order = self._confirmed()  # the officer created it
        self._receive(order)
        bill = self._bill(order)
        self._standin(self.director, self.officer).action_activate()
        with self.assertRaisesRegex(UserError, "stand-in"):
            bill.with_user(self.officer).action_his_cosign()

    def test_cash_payment_by_standin_is_detected(self):
        self._job(self.finance2, "Accountant (test)", "his_purchase_finance.group_finance")
        order = self._confirmed()  # the officer created it
        self._receive(order)
        bill = self._bill(order)
        self._standin(self.finance2, self.officer).action_activate()
        with self.assertRaisesRegex(UserError, "stand-in"):
            self._register(
                bill, user=self.officer, journal_id=self._cash().id, his_bank_reference=False
            ).action_create_payments()

    def test_active_standin_counts_until_it_is_ended(self):
        record = self._standin(self.finance_head, self.officer)
        record.action_activate()
        yesterday = fields.Date.today() - timedelta(days=1)
        record.write({"date_from": yesterday, "date_to": yesterday})  # the daily job has not ended it yet
        bill = self._released_bill()
        self._register(bill, user=self.officer).action_create_payments()
        line = self.env["his.purchase.step"]._his_file_steps(bill).filtered(lambda s: s.step == "payment_posted")
        self.assertEqual(line.standin_id, record)

    def test_standin_message_names_who_can_act(self):
        order = self._confirmed()
        self._receive(order)
        bill = self._bill(order)
        self._standin(self.finance_head, self.officer).action_activate()
        with self.assertRaisesRegex(UserError, "Can act: .*Head of Finance"):
            self._register(bill, user=self.officer).action_create_payments()

    # Un interim ne devient pas un cumul permanent (2026-12-16) : le compte tient deja les groupes.

    def _buyer_standing_in(self):
        job = self._job(self.manager, "Buyer (test)", "purchase.group_purchase_manager")
        with before_the_pairs():  # his permanent right comes from the post only
            self.manager.group_ids = [(6, 0, (self.env.ref("base.group_user") | job.role_ids.group_ids).ids)]
        self._standin(self.finance_head, self.manager).action_activate()
        self.assertTrue(self.manager.has_group("his_purchase_finance.group_finance_head"))
        return job

    def test_standin_does_not_make_finance_permanent(self):
        job = self._buyer_standing_in()
        finance = self.env.ref("his_purchase_finance.group_finance")
        role = self.env["his.role"].create({"name": "Finance (test)", "group_ids": [(6, 0, finance.ids)]})
        both = self.env["hr.job"].create({"name": "Both", "role_ids": [(6, 0, (role | job.role_ids).ids)]})
        for name, change in {
            "post gets the role": lambda: job.write({"role_ids": [(4, role.id)]}),
            "role gets the group": lambda: job.role_ids.write({"group_ids": [(4, finance.id)]}),
            "moves to another post": lambda: self.manager.employee_ids.write({"job_id": both.id}),
        }.items():
            refused = self.assertRaisesRegex(ValidationError, "two incompatible roles")
            with self.subTest(name), refused, self.cr.savepoint():
                change()
        self.env["his.standin"].search([("standin_id", "=", self.manager.id)]).action_end()
        self.assertFalse(self.manager.has_group("his_purchase_finance.group_finance"))
        self.assertTrue(self.manager.has_group("purchase.group_purchase_manager"))

    def test_only_purchasing_stands_in_for_finance_across_a_pair(self):
        self._job(self.storekeeper, "Storekeeper (test)", "stock.group_stock_user")
        with self.assertRaisesRegex(ValidationError, "two incompatible roles"):
            self._standin(self.finance_head, self.storekeeper).action_activate()

    def test_two_standins_do_not_add_up_to_a_pair(self):
        self._job(self.manager, "Buyer (test)", "purchase.group_purchase_manager")
        self._standin(self.manager, self.outsider).action_activate()
        with self.assertRaisesRegex(ValidationError, "incompatible|never stands in"):
            self._standin(self.finance_head, self.outsider).action_activate()
