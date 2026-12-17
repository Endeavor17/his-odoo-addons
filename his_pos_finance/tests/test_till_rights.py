# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.addons.his_pos_finance.hooks import post_init_hook
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisPosFinanceCase


@tagged("post_install", "-at_install")
class TestTillRights(HisPosFinanceCase):
    def test_cash_in_out_refused_on_tills(self):
        session = self._open_session(self.cafeteria)
        with self.assertRaisesRegex(UserError, "hand over"):
            session.with_user(self.pos_manager).try_cash_in_out(
                "out", 100, "fournisseur", False, {"translatedType": "out"}
            )
        self.assertFalse(session.statement_line_ids)

    def test_install_moves_existing_cashiers_to_basic(self):
        self.cafeteria.module_pos_hr = True
        role = self.env["his.role"].create({"name": "Caisse Cafet", "pos_config_ids": [(6, 0, self.cafeteria.ids)]})
        poste = self.env["hr.job"].create({"name": "Caissier", "role_ids": [(6, 0, role.ids)]})
        rym = self.env["hr.employee"].create({"name": "Rym", "pin": "1234", "job_id": poste.id})
        # etat d'avant le module : caissiere « avancee »
        self.cafeteria.write({"advanced_employee_ids": [(6, 0, rym.ids)], "basic_employee_ids": [(5, 0, 0)]})
        post_init_hook(self.env)
        self.assertIn(rym, self.cafeteria.basic_employee_ids)
        self.assertNotIn(rym, self.cafeteria.advanced_employee_ids)

    def test_till_cash_move_cannot_be_deleted(self):
        session = self._open_session(self.cafeteria)
        self._sell_cash(session, 600)
        session.with_user(self.counter).his_handover(500, "")
        line = session.statement_line_ids
        with self.assertRaisesRegex(UserError, "never deleted"):
            session.with_user(self.pos_manager).delete_cash_in_out(line.id, self.pos_manager.partner_id.id)
        self.assertTrue(line.exists())

    def _refund(self, order, user):
        refund = self.env["pos.order"].browse(order.with_user(user).refund()["res_id"]).with_user(user)
        cash = refund.session_id.payment_method_ids.filtered("is_cash_count")[:1]
        refund.add_payment({"pos_order_id": refund.id, "amount": refund.amount_total, "payment_method_id": cash.id})
        return refund

    def test_refund_needs_manager_authorisation(self):
        session = self._open_session(self.cafeteria)
        order = self._sell_cash(session, 600)
        refund = self._refund(order, self.counter)
        with self.assertRaisesRegex(UserError, "authorisation of a POS manager"):
            refund.action_pos_order_paid()
        with self.assertRaisesRegex(AccessError, "paid order"):
            refund.write({"state": "paid"})
        self.assertEqual(refund.state, "draft")

    def test_refund_does_not_copy_an_authorisation(self):
        session = self._open_session(self.cafeteria)
        order = self._sell_cash(session, 600)
        chef = self.env["hr.employee"].create({"name": "Chef POS", "user_id": self.pos_manager.id, "pin": "4321"})
        order.lines.write(
            {"his_authorization_kind": "discount", "his_authorized_by_id": chef.id, "his_authorization_reason": "x"}
        )
        line = self._refund(order, self.counter).lines
        self.assertFalse(line.his_authorization_kind or line.his_authorized_by_id or line.his_authorization_reason)

    def test_authorised_refund_passes(self):
        self.cafeteria.module_pos_hr = True
        chef = self.env["hr.employee"].create({"name": "Chef POS", "user_id": self.pos_manager.id, "pin": "4321"})
        self.assertIn(chef, self.cafeteria.advanced_employee_ids)
        cashier = self.env["hr.employee"].create({"name": "Rym", "pin": "1111"})
        session = self._open_session(self.cafeteria)
        refund = self._refund(self._sell_cash(session, 600), self.counter)
        refund.lines.write({"his_authorization_kind": "refund", "his_authorized_by_id": cashier.id})
        with self.assertRaisesRegex(UserError, "authorisation of a POS manager"):
            refund.action_pos_order_paid()
        refund.lines.his_authorized_by_id = chef
        refund.action_pos_order_paid()
        self.assertEqual(refund.state, "paid")

    def test_refund_needs_its_original_ticket(self):
        session = self._open_session(self.cafeteria)
        with self.assertRaisesRegex(UserError, "original ticket"):
            self._sell_cash(session, -600, user=self.counter, qty=-1)

    def test_manager_refunds_from_the_back_office(self):
        session = self._open_session(self.cafeteria)
        refund = self._refund(self._sell_cash(session, 600), self.pos_manager)
        refund.action_pos_order_paid()
        self.assertEqual(refund.state, "paid")
        self.assertEqual(refund.lines.his_authorization_kind, "refund")
        self.assertIn(self.pos_manager.name, refund.lines.his_authorization_reason)

    def test_paid_order_is_not_rewritten(self):
        session = self._open_session(self.cafeteria)
        order = self._sell_cash(session, 600, user=self.counter).with_user(self.counter)
        cash = order.payment_ids.payment_method_id
        minus = {"product_id": self.product.id, "qty": -1, "price_unit": 600, "price_subtotal": -600}
        minus["price_subtotal_incl"] = -600
        steps = {
            "payment amount": lambda: order.payment_ids.write({"amount": 100}),
            "payment removed": lambda: order.payment_ids.unlink(),
            "payment added": lambda: order.add_payment(
                {"pos_order_id": order.id, "amount": -300, "payment_method_id": cash.id}
            ),
            "line price": lambda: order.lines.write({"price_unit": 100}),
            "line removed": lambda: order.lines.unlink(),
            "line added": lambda: (
                self.env["pos.order.line"].with_user(self.counter).create({"order_id": order.id, **minus})
            ),
            "total": lambda: order.write({"amount_total": 100}),
            "session": lambda: order.write({"session_id": False}),
            "fiscal position": lambda: order.write({"fiscal_position_id": False}),
            "nested": lambda: order.write({"lines": [(0, 0, minus)]}),
        }
        for name, step in steps.items():
            with self.subTest(name), self.assertRaisesRegex(AccessError, "paid order"), self.cr.savepoint():
                step()
        order.write({"nb_print": 1})  # la caisse compte les impressions
        self.assertEqual((order.amount_total, order.payment_ids.amount), (600, 600))

    def test_draft_is_paid_through_its_step(self):
        session = self._open_session(self.cafeteria)
        order = self._sell_cash(session, 600, state="draft").with_user(self.counter)
        self.assertEqual(order.state, "draft")
        with self.assertRaisesRegex(AccessError, "paid order"):
            order.write({"state": "paid", "lines": [(0, 0, {"product_id": self.product.id, "qty": -1})]})

    def test_refund_stays_within_its_ticket(self):
        self.cafeteria.module_pos_hr = True
        chef = self.env["hr.employee"].create({"name": "Chef POS", "user_id": self.pos_manager.id, "pin": "4321"})
        session = self._open_session(self.cafeteria)
        order = self._sell_cash(session, 600)
        other = self.env["product.product"].create({"name": "Autre", "available_in_pos": True, "taxes_id": False})

        def refund(**vals):
            back = self._refund(order, self.counter)
            back.lines.write({"his_authorization_kind": "refund", "his_authorized_by_id": chef.id, **vals})
            return back

        for vals in ({"product_id": other.id}, {"price_unit": 5000}, {"qty": -3}):
            with self.subTest(vals), self.assertRaisesRegex(UserError, "more than its ticket"), self.cr.savepoint():
                refund(**vals).action_pos_order_paid()
        first = refund()
        first.action_pos_order_paid()
        self.assertEqual(first.state, "paid")
        again = first.sudo().copy(
            {"state": "draft", "payment_ids": False}
        )  # le coeur ne le propose plus, un appel le peut
        again.lines.write(
            {
                "refunded_orderline_id": order.lines.id,
                "his_authorization_kind": "refund",
                "his_authorized_by_id": chef.id,
            }
        )
        with self.assertRaisesRegex(UserError, "more than its ticket"):
            again.with_user(self.counter).action_pos_order_paid()

    def test_order_is_not_paid_in_a_closed_session(self):
        session = self._open_session(self.cafeteria)
        order = self._sell_cash(session, 600, state="draft")
        self.env.flush_all()
        self.env.cr.execute("UPDATE pos_session SET state = 'closed' WHERE id = %s", [session.id])
        self.env.invalidate_all()
        with self.assertRaisesRegex(UserError, "is closed"):
            order.with_user(self.counter).action_pos_order_paid()

    def test_money_goes_back_only_with_a_refund(self):
        """Ce que l'appelant annonce (total, paye, sous-total) ne compte pas : les lignes et les paiements, si."""
        self.cafeteria.module_pos_hr = True
        chef = self.env["hr.employee"].create({"name": "Chef POS", "user_id": self.pos_manager.id, "pin": "4321"})
        session = self._open_session(self.cafeteria)
        sale = self._sell_cash(session, 600)
        cash = sale.payment_ids.payment_method_id
        plus = {"product_id": self.product.id, "qty": 1, "price_unit": 600, "tax_ids": [(6, 0, [])]}
        plus.update(price_subtotal=600, price_subtotal_incl=600)
        ok = {
            "refunded_orderline_id": sale.lines.id,
            "his_authorization_kind": "refund",
            "his_authorized_by_id": chef.id,
        }
        back = {**plus, "qty": -1, "price_subtotal": -600, "price_subtotal_incl": -600, **ok}
        cases = {
            "negative price, positive subtotal": ([{**plus, "price_unit": -600}], -600, -600),
            "no line": ([], -600, -600),
            "a sale that pays out": ([plus], 600, -600),
            "more than the refund": ([back], -5000, -5000),
            "the same ticket twice": ([back, back], -1200, -1200),
        }
        for name, (lines, total, paid) in cases.items():
            with self.subTest(name), self.assertRaises(UserError), self.cr.savepoint():
                order = (
                    self.env["pos.order"]
                    .with_user(self.counter)
                    .create(
                        {
                            "session_id": session.id,
                            "lines": [(0, 0, vals) for vals in lines],
                            "amount_total": total,
                            "amount_paid": total,
                            "amount_tax": 0,
                            "amount_return": 0,
                        }
                    )
                )
                self.env["pos.payment"].with_user(self.counter).create(
                    {"pos_order_id": order.id, "amount": paid, "payment_method_id": cash.id}
                )
                order.action_pos_order_paid()

    def test_announced_total_is_recomputed(self):
        """Ce qui est paye se lit des lignes et des paiements."""
        session = self._open_session(self.cafeteria)
        cash = self._sell_cash(session, 600).payment_ids.payment_method_id
        line = {"product_id": self.product.id, "qty": 1, "price_unit": 600, "tax_ids": [(6, 0, [])]}
        line.update(price_subtotal=100, price_subtotal_incl=100)
        order = (
            self.env["pos.order"]
            .with_user(self.counter)
            .create(
                {
                    "session_id": session.id,
                    "lines": [(0, 0, line)],
                    "amount_total": 100,
                    "amount_paid": 100,
                    "amount_tax": 0,
                    "amount_return": 0,
                }
            )
        )
        self.env["pos.payment"].with_user(self.counter).create(
            {"pos_order_id": order.id, "amount": 100, "payment_method_id": cash.id}
        )
        with self.assertRaises(UserError), self.cr.savepoint():
            order.with_user(self.counter).action_pos_order_paid()

    def test_discount_needs_manager_authorisation(self):
        """Une remise porte l'autorisation d'un responsable."""
        self.cafeteria.module_pos_hr = True
        chef = self.env["hr.employee"].create({"name": "Chef Remise", "user_id": self.pos_manager.id, "pin": "4322"})
        session = self._open_session(self.cafeteria)
        cash = self._sell_cash(session, 600).payment_ids.payment_method_id
        line = {"product_id": self.product.id, "qty": 1, "price_unit": 600, "discount": 50, "tax_ids": [(6, 0, [])]}
        line.update(price_subtotal=300, price_subtotal_incl=300)
        signed = {"his_authorization_kind": "discount", "his_authorized_by_id": chef.id}

        def sell(vals):
            order = (
                self.env["pos.order"]
                .with_user(self.counter)
                .create(
                    {
                        "session_id": session.id,
                        "lines": [(0, 0, vals)],
                        "amount_total": 300,
                        "amount_paid": 300,
                        "amount_tax": 0,
                        "amount_return": 0,
                    }
                )
            )
            self.env["pos.payment"].with_user(self.counter).create(
                {"pos_order_id": order.id, "amount": 300, "payment_method_id": cash.id}
            )
            order.with_user(self.counter).action_pos_order_paid()
            return order

        with self.assertRaisesRegex(UserError, "authorisation of a POS manager"), self.cr.savepoint():
            sell(line)
        cashier = self.env["hr.employee"].create({"name": "Caissier", "pin": "1111"})
        with self.assertRaisesRegex(UserError, "authorisation of a POS manager"), self.cr.savepoint():
            sell({**line, "his_authorization_kind": "discount", "his_authorized_by_id": cashier.id})
        self.assertEqual(sell({**line, **signed}).state, "paid")

    def test_manager_discounts_from_the_back_office(self):
        session = self._open_session(self.cafeteria)
        order = self._sell_cash(session, 300, user=self.pos_manager, state="draft")
        order.lines.write({"discount": 50, "price_unit": 600})
        order.with_user(self.pos_manager).action_pos_order_paid()
        self.assertEqual(order.lines.his_authorization_kind, "discount")
