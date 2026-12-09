# Part of Odoo. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import HisFinanceCase


@tagged("post_install", "-at_install")
class TestThresholds(HisFinanceCase):
    def test_default_thresholds(self):
        self.assertEqual(
            (
                self.company.his_director_quote_threshold,
                self.company.his_finance_head_order_threshold,
                self.company.his_payment_cosign_threshold,
            ),
            (100_000, 1_000_000, 1_000_000),
        )

    def test_accountant_cannot_confirm_large_order(self):
        order = self._offer(price=500_000)  # 2 x 500,000 = 1,000,000 excl. tax
        self._send(order)
        self.assertFalse(order.with_user(self.finance).his_can_confirm)
        with self.assertRaisesRegex(UserError, "Finance Head"):
            order.with_user(self.finance).button_confirm()

    def test_finance_head_confirms_large_order(self):
        order = self._offer(price=500_000)
        self._send(order)
        self.assertTrue(order.with_user(self.finance_head).his_can_confirm)
        order.with_user(self.finance_head).button_confirm()
        self.assertEqual(order.state, "to approve")

    def test_quote_from_100k_waits_for_director(self):
        order = self._offer(price=50_000)  # 100,000 excl. tax
        self._send(order)
        order.with_user(self.finance).button_confirm()
        self.assertEqual(order.state, "to approve")
        with self.assertRaisesRegex(UserError, "executive director"):
            order.with_user(self.manager).button_approve()
        order.with_user(self.director).button_approve()
        self.assertEqual(order.state, "purchase")

    def test_quote_below_100k_goes_through(self):
        order = self._offer(price=49_999)
        self._send(order)
        order.with_user(self.finance).button_confirm()
        order.with_user(self.manager).button_approve()
        self.assertEqual(order.state, "purchase")

    def test_director_approval_logs_quote_approved(self):
        order = self._offer(price=50_000)
        self._send(order)
        order.with_user(self.finance).button_confirm()
        order.with_user(self.director).button_approve()
        steps = self.env["his.purchase.step"]._his_file_steps(order).filtered(lambda s: s.step == "quote_approved")
        self.assertEqual(steps.user_id, self.director)

    def test_threshold_in_company_currency(self):
        eur = self.env.ref("base.EUR")
        eur.active = True
        self.env["res.currency.rate"].create(
            {
                "currency_id": eur.id,
                "rate": 0.5,
                "name": fields.Date.today() - relativedelta(days=1),
                "company_id": self.company.id,
            }
        )
        order = self._offer(price=30_000)
        order.currency_id = eur
        order.order_line.price_unit = 30_000  # 60,000 EUR = 120,000 in company currency
        self.assertTrue(order._his_director_reason())

    def test_pos_finance_head_still_works(self):
        group = self.env.ref("his_purchase_finance.group_finance_head")
        role = self.env.ref("his_pos_finance.role_finance_head", raise_if_not_found=False)
        if role:  # his_pos_finance installed alongside
            self.assertIn(group, role.group_ids)
        self.assertIn(self.env.ref("his_purchase_finance.group_finance"), group.implied_ids)
