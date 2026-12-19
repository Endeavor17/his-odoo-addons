# Part of Odoo. See LICENSE file for full copyright and licensing details.
import threading
import time
from unittest.mock import patch

from odoo.tests import TransactionCase, new_test_user, tagged

from .common import enable_llm

QWEN = "qwen/qwen4-35b-a3b"
MINIMAX = "minimaxai/minimax-m3.1-flash"
COMPLETE = "odoo.addons.his_mascot.tools.llm.complete"
CLOCK = "odoo.addons.his_mascot.models.his_mascot_pipeline._clock"
CARD = ({"tool": "find_menu", "arguments": {"query": "discuss"}}, None)


def _reset_marks(registry):
    with registry.cursor() as cr:
        cr.execute(
            "UPDATE his_mascot_llm_model SET down_until = NULL, down_since = NULL, down_reason = NULL, missing = false"
            " WHERE down_until IS NOT NULL OR down_since IS NOT NULL OR missing"
        )


@tagged("post_install", "-at_install")
class TestLlmMarks(TransactionCase):
    """Les marques s'ecrivent dans leur propre transaction : on les lit par une autre, jamais par celle du test
    (son instantane est fige depuis le debut de la classe)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Model = cls.env["his.mascot.llm.model"]
        cls.ids = {
            QWEN: cls.env.ref("his_mascot.llm_model_qwen").id,
            MINIMAX: cls.env.ref("his_mascot.llm_model_minimax").id,
        }

    def tearDown(self):
        _reset_marks(self.registry)
        super().tearDown()

    def _row(self, name):
        with self.registry.cursor() as cr:
            cr.execute(
                "SELECT down_until - (now() AT TIME ZONE 'UTC'), down_since, down_reason, write_uid, write_date"
                " FROM his_mascot_llm_model WHERE id = %s",
                [self.ids[name]],
            )
            return cr.fetchone()

    def test_mark_model_level(self):
        before = self._row(QWEN)
        with self.assertLogs("odoo.addons.his_mascot", level="INFO") as logs:
            self.Model._mark([self.ids[QWEN]], "timeout", 15)
        left, since, reason, write_uid, write_date = self._row(QWEN)
        self.assertAlmostEqual(left.total_seconds(), 900, delta=30)
        self.assertTrue(since)
        self.assertEqual(reason, "timeout")
        # la marque ne dit pas qui a pose la question
        self.assertEqual((write_uid, write_date), before[3:])
        self.assertEqual([r.getMessage() for r in logs.records], [f"Mascot model ['{QWEN}'] marked down: timeout"])
        self.assertIsNone(self._row(MINIMAX)[2])

    def test_mark_keeps_since_and_longer_mark(self):
        self.Model._mark([self.ids[QWEN]], "timeout", 15)
        since = self._row(QWEN)[1]
        self.Model._mark(list(self.ids.values()), "key_refused", 1)
        left, since_after, reason = self._row(QWEN)[:3]
        # une marque de 15 minutes n'est pas raccourcie par une panne d'une minute du fournisseur
        self.assertGreater(left.total_seconds(), 800)
        self.assertEqual((since_after, reason), (since, "timeout"))
        left, _since, reason = self._row(MINIMAX)[:3]
        self.assertAlmostEqual(left.total_seconds(), 60, delta=30)
        self.assertEqual(reason, "key_refused")

    def test_clear(self):
        self.Model._mark([self.ids[QWEN]], "overloaded", 15)
        self.Model._clear([self.ids[QWEN]])
        self.assertEqual(self._row(QWEN)[:3], (None, None, None))

    def test_an_answer_clears_provider_marks_everywhere(self):
        # un 200 prouve que la cle, la limite et le reseau vont bien : la ligne jamais essayee ne reste pas « en echec »
        self.Model._mark(list(self.ids.values()), "rate_limited", 1)
        self.Model._clear([self.ids[QWEN]])
        self.assertIsNone(self._row(MINIMAX)[2])
        # une panne propre a un modele reste
        self.Model._mark([self.ids[MINIMAX]], "timeout", 15)
        self.Model._clear([self.ids[QWEN]])
        self.assertEqual(self._row(MINIMAX)[2], "timeout")

    def test_locked_row_is_skipped(self):
        # un admin enregistre la liste pendant qu'une question echoue : la question n'attend pas
        locker = self.registry.cursor()
        try:
            locker.execute("SELECT id FROM his_mascot_llm_model WHERE id = %s FOR UPDATE", [self.ids[QWEN]])
            # dans un fil : sans SKIP LOCKED, il attendrait le verrou et le test le dirait au lieu de bloquer
            worker = threading.Thread(target=self.Model._mark, args=([self.ids[QWEN]], "timeout", 15), daemon=True)
            start = time.monotonic()
            worker.start()
            worker.join(5)
            self.assertFalse(worker.is_alive(), "the mark waited for the lock")
            self.assertLess(time.monotonic() - start, 5)
        finally:
            locker.rollback()
            locker.close()
        self.assertIsNone(self._row(QWEN)[2])


@tagged("post_install", "-at_install")
class TestLlmSwitching(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, login="mascot_switch_emp", groups="base.group_user")
        enable_llm(cls.env, [cls.user])
        cls.pipe = cls.env["his.mascot.pipeline"].with_user(cls.user)
        cls.Model = cls.env["his.mascot.llm.model"]
        cls.qwen = cls.env.ref("his_mascot.llm_model_qwen")
        cls.minimax = cls.env.ref("his_mascot.llm_model_minimax")

    def _ask(self, results, usable=None, clock=None, text="where is discuss"):
        Model = type(self.Model)
        usable = self.qwen | self.minimax if usable is None else usable
        with (
            patch.object(type(self.env["his.mascot.usage"]), "_reserve", return_value=True) as reserve,
            patch.object(Model, "_usable", return_value=usable),
            patch.object(Model, "_mark") as mark,
            patch.object(Model, "_clear") as clear,
            patch(COMPLETE, side_effect=results) as complete,
            patch(CLOCK, side_effect=clock or [0.0] * 10),
        ):
            reply = self.pipe._reply(text)
        return reply, complete, mark, clear, reserve

    def _models(self, complete):
        return [c.args[2]["model"] for c in complete.call_args_list]

    def test_switches_on_timeout(self):
        reply, complete, mark, clear, _reserve = self._ask([(None, "timeout"), CARD])
        self.assertEqual(reply["kind"], "card")
        self.assertEqual(self._models(complete), [QWEN, MINIMAX])
        self.assertEqual([c.args[3] for c in complete.call_args_list], [8, 8])
        mark.assert_called_once_with(self.qwen.ids, "timeout", 15)
        clear.assert_not_called()

    def test_down_model_skipped(self):
        _reply, complete, *_ = self._ask([CARD], usable=self.minimax)
        self.assertEqual(self._models(complete), [MINIMAX])

    def test_success_clears_an_old_mark(self):
        self.qwen.write({"down_since": "2026-12-19 08:00:00", "down_reason": "timeout"})
        _reply, _complete, mark, clear, _reserve = self._ask([CARD])
        clear.assert_called_once_with(self.qwen.ids)
        mark.assert_not_called()

    def test_success_without_mark_writes_nothing(self):
        _reply, _complete, mark, clear, _reserve = self._ask([CARD])
        clear.assert_not_called()
        mark.assert_not_called()

    def test_provider_failure_marks_all_one_minute(self):
        every = self.Model.sudo().search([]).ids
        for failure in ("key_refused", "rate_limited", "unreachable"):
            reply, complete, mark, _clear, _reserve = self._ask([(None, failure), CARD])
            self.assertEqual(complete.call_count, 1, failure)
            mark.assert_called_once_with(every, failure, 1)
            self.assertIn(reply["kind"], ("scripted", "fallback"))

    def test_all_down_no_call_no_reservation(self):
        with patch.object(type(self.pipe), "_acquire_slot") as slot:
            reply, complete, _mark, _clear, reserve = self._ask([CARD], usable=self.Model.browse())
        self.assertIn(reply["kind"], ("scripted", "fallback"))
        complete.assert_not_called()
        reserve.assert_not_called()
        slot.assert_not_called()

    def test_never_a_third_attempt(self):
        third = self.Model.create({"name": "third/model", "sequence": 30})
        _reply, complete, mark, *_ = self._ask(
            [(None, "timeout"), (None, "overloaded"), CARD], usable=self.qwen | self.minimax | third
        )
        self.assertEqual(complete.call_count, 2)
        self.assertEqual(mark.call_count, 2)

    def test_second_attempt_needs_two_seconds(self):
        # budget 8 + 4 = 12 s ; le premier echoue a 10,5 s : il reste 1,5 s
        _reply, complete, *_ = self._ask([(None, "timeout"), CARD], clock=[0.0, 0.0, 10.5])
        self.assertEqual(complete.call_count, 1)

    def test_short_attempt_timeout_does_not_mark(self):
        _reply, complete, mark, *_ = self._ask([(None, "overloaded"), (None, "timeout")], clock=[0.0, 0.0, 7.0])
        self.assertEqual([c.args[3] for c in complete.call_args_list], [8, 5.0])
        mark.assert_called_once_with(self.qwen.ids, "overloaded", 15)

    def test_one_reservation_for_two_attempts(self):
        _reply, _complete, _mark, _clear, reserve = self._ask([(None, "timeout"), CARD])
        reserve.assert_called_once()

    def test_alive_but_empty_is_not_a_failure(self):
        reply, complete, mark, *_ = self._ask([(None, None), CARD])
        self.assertEqual(complete.call_count, 1)
        mark.assert_not_called()
        self.assertIn(reply["kind"], ("scripted", "fallback"))

    def test_employee_reads_the_list(self):
        # _usable reel, en sudo : aucune erreur d'acces pour une personne sans droits d'admin
        with (
            patch.object(type(self.env["his.mascot.usage"]), "_reserve", return_value=True),
            patch(COMPLETE, side_effect=[CARD]) as complete,
        ):
            reply = self.pipe._reply("where is discuss")
        self.assertEqual(reply["kind"], "card")
        self.assertEqual(self._models(complete), [QWEN])
