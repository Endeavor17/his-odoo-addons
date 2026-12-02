from datetime import datetime

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import HisTrainingCase


@tagged("post_install", "-at_install")
class TestOrder(HisTrainingCase):
    def _acts(self, record, user):
        return record.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def test_order_sent_to_finance(self):
        session = self._ready()
        order = self._order(session)
        self.assertEqual(order.partner_id, self.school)
        self.assertEqual(len(order.order_line), 1)
        self.assertEqual(order.order_line.price_unit, 50000)
        self.assertEqual(order.order_line.product_id, self.env.ref("his_hr_training.product_training_service"))
        self.assertTrue(order._his_quote_files())
        self.assertTrue(order.his_sent_to_finance_on)
        self.assertEqual(order.his_chosen_by_id, self.training_user)
        self.assertEqual(order.his_training_event_id, session)
        self.assertEqual(session.his_order_due, datetime(2027, 3, 11, 10, 0))
        # La Finance a sa propre tache « confirmer la commande » (suivi des achats).
        self.assertTrue(order.sudo().activity_ids.filtered(lambda a: self.finance_user in a.user_id))

    def test_order_follows_finance_rules(self):
        session = self._ready(his_cost=150000)
        # Au-dessus de la ligne du plan : exception, approuvee par les deux.
        self.assertEqual(session.his_training_state, "exception")
        session.with_user(self.head_user).action_his_approve_exception()
        session.with_user(self.director_user).action_his_approve_exception()
        with self.assertRaises(UserError):
            self._order(session, note="")
        self.assertFalse(session.his_order_id)
        self._order(session, note="Only approved school for this theme.")
        self.assertTrue(session.his_order_id.his_sent_to_finance_on)
        self.school.vat = False
        other = self._ready(date_begin=datetime(2027, 3, 24, 8, 0), date_end=datetime(2027, 3, 24, 16, 0))
        with self.assertRaises(UserError):
            self._order(other)

    def test_order_needs_ready_session_and_proforma(self):
        session = self._session()
        with self.assertRaises(UserError):
            self._order(session)

    def test_order_late_reminder_then_head(self):
        session = self._ready()
        order = self._order(session)
        Plan = self.env["his.hr.training.plan"]
        Plan._cron_his_training(now=datetime(2027, 3, 11, 9, 0))
        self.assertFalse(session.his_order_reminded)
        Plan._cron_his_training(now=datetime(2027, 3, 11, 11, 0))
        self.assertTrue(session.his_order_reminded)
        self.assertIn("needed this order", order.message_ids[0].body)
        self.assertFalse(self._acts(session, self.head_user))
        Plan._cron_his_training(now=datetime(2027, 3, 12, 11, 0))
        Plan._cron_his_training(now=datetime(2027, 3, 12, 12, 0))
        self.assertEqual(len(self._acts(session, self.head_user)), 1)

    def test_confirmed_order_confirms_session(self):
        session = self._ready()
        self._register(session, self.employee).with_user(self.manager_user).action_his_confirm()
        order = self._order(session)
        self._confirm_order(order)
        self.assertEqual(order.state, "purchase")
        self.assertEqual(session.his_training_state, "confirmed")

    def test_committed_counts_confirmed_training_orders(self):
        session = self._ready()
        plan = session.his_plan_line_id.plan_id
        order = self._order(session)
        self.assertEqual(plan.committed_amount, 0)
        self._confirm_order(order)
        plan.invalidate_recordset(["committed_amount", "remaining"])
        self.assertEqual(plan.committed_amount, 50000)
        self.assertEqual(plan.remaining, 150000)

    def test_training_user_attests_service(self):
        session = self._ready()
        order = self._order(session)
        self._confirm_order(order)
        self.assertFalse(order._his_may_certify_service(self.manager_user))
        order.with_user(self.training_user)._his_certify_service("23/03/2027", "")
        self.assertTrue(order.his_service_done_on)

    def test_inhouse_session_needs_no_order(self):
        plan = self._approved_plan()
        session = self._session(
            his_provider_kind="inhouse", his_provider_id=False, his_cost=0, his_plan_line_id=plan.line_ids.id
        )
        session.with_user(self.training_user).action_his_collect_documents()
        self._doc(session, "technical_sheet")
        session.with_user(self.training_user).action_his_check()
        self.assertEqual(session.his_training_state, "ready")
        with self.assertRaises(UserError):
            self._order(session)
        self._register(session, self.employee).with_user(self.manager_user).action_his_confirm()
        self.assertEqual(session.his_training_state, "confirmed")
