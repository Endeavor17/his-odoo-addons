# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import HisPosFinanceCase


@tagged("post_install", "-at_install")
class TestSessionGaps(HisPosFinanceCase):
    def _counted(self, session, counted, notes):
        session.post_closing_cash_details(counted)
        session.invalidate_recordset()  # la caisse envoie chaque etape par sa propre requete
        session.update_closing_control_state_session(notes)
        return session.close_session_from_ui()

    def test_close_with_gap_needs_notes(self):
        session = self._open_session(self.cafeteria)
        self._sell_cash(session, 600)
        result = self._counted(session, 590, "")
        self.assertFalse(result["successful"])
        self.assertIn("Explain", result["message"])
        self.assertNotEqual(session.state, "closed")

    def test_close_with_gap_opens_form_on_476(self):
        session = self._open_session(self.cafeteria)
        self._sell_cash(session, 600)
        self.assertTrue(self._counted(session, 590, "Erreur de monnaie")["successful"])
        form = session.his_discrepancy_ids
        self.assertEqual((form.kind, form.amount, form.explanation), ("closing", -10, "Erreur de monnaie"))
        self.assertEqual(form.journal_id.code, "CCAF")
        self.assertIn("476000", form.provisional_move_id.line_ids.account_id.mapped("code"))
        self.assertEqual(self._balance("476000"), 10)

    def test_close_without_gap_opens_nothing(self):
        session = self._open_session(self.cafeteria)
        self._sell_cash(session, 600)
        self.assertTrue(self._counted(session, 600, "")["successful"])
        self.assertFalse(session.his_discrepancy_ids)

    def test_back_end_close_without_notes_still_opens_form(self):
        session = self._open_session(self.cafeteria)
        self._sell_cash(session, 600)
        session.cash_register_balance_end_real = 590
        session.with_user(self.pos_manager).action_pos_session_closing_control()
        self.assertEqual(session.state, "closed")
        self.assertEqual(session.his_discrepancy_ids.amount, -10)
        self.assertFalse(session.his_discrepancy_ids.explanation)

    def test_sub_rounding_gap_ignored(self):
        session = self._open_session(self.cafeteria)
        self._sell_cash(session, 600)
        self.assertTrue(self._counted(session, 600.004, "")["successful"])
        self.assertFalse(session.his_discrepancy_ids)

    def test_opening_gap_posts_once(self):
        first = self._open_session(self.cafeteria)
        self._sell_cash(first, 1000)
        self._counted(first, 1000, "")
        second = self._open_session(self.cafeteria, cashbox=980, notes="Billet manquant")
        self.assertEqual(second.cash_register_balance_start, 1000)
        self.assertEqual(second.cash_register_balance_end, 980)  # attendu = compte, pas 960
        form = second.his_discrepancy_ids
        self.assertEqual((form.kind, form.amount, form.explanation), ("opening", -20, "Billet manquant"))
        self.assertEqual(self._balance("476000"), 20)

    def test_opening_without_gap_opens_nothing(self):
        first = self._open_session(self.cafeteria)
        self._sell_cash(first, 1000)
        self._counted(first, 1000, "")
        second = self._open_session(self.cafeteria, cashbox=1000)
        self.assertFalse(second.his_discrepancy_ids)
        self.assertFalse(second.statement_line_ids)

    # ------------------------------------------------------------------
    # Les soldes ne changent que par l'ouverture, le comptage et la fermeture
    # ------------------------------------------------------------------

    def test_cashier_cannot_rewrite_till_balances(self):
        session = self._open_session(self.cafeteria)
        self._sell_cash(session, 600)
        counter = session.with_user(self.counter)
        for vals in (
            {"cash_register_balance_start": 100.0},
            {"cash_real_transaction": -100.0},
            {"rescue": True},
            {"config_id": self.restaurant.id},
            {"state": "closed"},
        ):
            with self.subTest(vals), self.assertRaisesRegex(AccessError, "Till balances"):
                counter.write(vals)
        session.invalidate_recordset()
        self.assertTrue(self._counted(session, session.cash_register_balance_end, "")["successful"])
        for vals in ({"cash_register_balance_end_real": 0.0}, {"state": "opened"}):
            with self.subTest(vals), self.assertRaisesRegex(AccessError, "Till balances"):
                counter.write(vals)

    def test_session_starts_from_fixed_values(self):
        first = self._open_session(self.cafeteria)
        self._sell_cash(first, 600)
        self._counted(first, 200, "Manquant")
        form = first.his_discrepancy_ids
        self.assertEqual(form.amount, -400)
        Session = self.env["pos.session"].with_user(self.counter)
        config = {"config_id": self.cafeteria.id}
        for vals in (
            {"state": "opened", "cash_register_balance_start": -500},
            {"rescue": True},
            {"his_discrepancy_ids": [(2, form.id)]},
            {"statement_line_ids": [(2, first.statement_line_ids[:1].id)]},
            {"order_ids": [(1, first.order_ids[:1].id, {"amount_total": 1})]},
        ):
            with self.subTest(vals), self.assertRaises(AccessError), self.cr.savepoint():
                Session.create({**config, **vals})
        with self.assertRaises(AccessError), self.cr.savepoint():
            Session.create({"config_id": self.restaurant.id})
        # ni le contexte ni les valeurs par defaut personnelles ne changent le depart
        Default = self.env["ir.default"].with_user(self.counter)
        Default.set("pos.session", "cash_register_balance_start", -500, user_id=True)
        Default.set("pos.session", "state", "opened", user_id=True)
        Default.set("pos.session", "rescue", True, user_id=True)
        self.cafeteria.with_user(self.counter).with_context(
            default_state="opened", default_his_discrepancy_ids=[(2, form.id)]
        ).open_ui()
        second = self.cafeteria.current_session_id
        self.assertEqual((second.state, second.rescue), ("opening_control", False))
        self.assertEqual(second.cash_register_balance_start, 200)
        self.assertTrue(form.exists())

    def test_session_does_not_go_back(self):
        session = self._open_session(self.cafeteria).with_user(self.counter)
        for vals in ({"state": "opening_control"}, {"user_id": self.pos_manager.id}, {"statement_line_ids": [(5,)]}):
            with self.subTest(vals), self.assertRaisesRegex(AccessError, "Till balances"):
                session.write(vals)
        session.write({"opening_notes": "Monnaie comptee"})

    def test_cash_line_is_never_written_by_hand(self):
        session = self._open_session(self.cafeteria)
        self._sell_cash(session, 600)
        session.with_user(self.counter).his_handover(500, "")
        # detacher le versement de la session changerait les especes attendues
        with self.assertRaisesRegex(UserError, "never deleted"):
            session.statement_line_ids.with_user(self.counter).write({"pos_session_id": False})
        self.pos_manager.group_ids |= self.env.ref("account.group_account_invoice")
        line = session.statement_line_ids.with_user(self.pos_manager)
        with self.assertRaisesRegex(UserError, "never deleted"):
            line.write({"pos_session_id": False})
        with self.assertRaisesRegex(UserError, "never deleted"):
            line.unlink()
        with self.assertRaisesRegex(UserError, "never deleted"):
            line.move_id.unlink()
        with self.assertRaises(AccessError):
            self.env["account.bank.statement.line"].with_user(self.counter).create(
                {"journal_id": session.cash_journal_id.id, "amount": -100, "pos_session_id": session.id}
            )

    def test_counter_account_runs_its_whole_day(self):
        """Ouvrir, vendre, verser, compter avec un ecart, fermer, rouvrir : le compte comptoir suffit."""
        self.cafeteria.with_user(self.counter).open_ui()
        session = self.cafeteria.current_session_id.with_user(self.counter)
        session.set_opening_control(session.cash_register_balance_start + 10, "Billet en plus")
        self.assertEqual(session.sudo().his_discrepancy_ids.kind, "opening")
        self._sell_cash(session, 600, user=self.counter)
        session.his_handover(500, "")
        session.invalidate_recordset()
        expected = session.cash_register_balance_end
        self.assertTrue(self._counted(session, expected - 5, "Erreur de monnaie")["successful"])
        self.assertEqual(session.state, "closed")
        self.assertEqual(session.cash_register_balance_end_real, expected - 5)
        self.assertEqual(sorted(session.sudo().his_discrepancy_ids.mapped("amount")), [-5, 10])
        self.cafeteria.with_user(self.counter).open_ui()
        self.assertEqual(self.cafeteria.current_session_id.cash_register_balance_start, expected - 5)
