# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
import re
from unittest.mock import patch

import requests
from odoo.tests import TransactionCase, new_test_user, tagged

from ..helpers import HELPERS
from ..models.his_mascot_pipeline import LOCK_KEY
from ..tools import llm
from .common import enable_llm
from .test_llm_client import answer, tool_call
from .test_llm_switching import _reset_marks

POST = "odoo.addons.his_mascot.tools.llm.requests.post"


@tagged("post_install", "-at_install")
class TestLlmPipeline(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(
            cls.env, login="zoubida.distinctlogin", name="Zoubida Distinctname", groups="base.group_user"
        )
        cls.user.email = "zoubida@distinct.example"
        cls.pilot = enable_llm(cls.env, [cls.user])
        cls.pipe = cls.env["his.mascot.pipeline"].with_user(cls.user)
        cls.Usage = cls.env["his.mascot.usage"]

    def setUp(self):
        super().setUp()
        self.max_usage = self._max_id("his_mascot_usage")
        self.max_count = self._max_id("his_mascot_helper_count")

    def tearDown(self):
        # _reserve et le compteur des aides ecrivent dans leur propre transaction : on les nettoie
        with self.registry.cursor() as cr:
            cr.execute("DELETE FROM his_mascot_usage WHERE id > %s", [self.max_usage])
            cr.execute("DELETE FROM his_mascot_helper_count WHERE id > %s", [self.max_count])
        # un modele en panne est marque dans sa propre transaction aussi
        _reset_marks(self.registry)
        super().tearDown()

    def _max_id(self, table):
        with self.registry.cursor() as cr:
            cr.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}")
            return cr.fetchone()[0]

    def _reserved(self):
        return patch.object(type(self.Usage), "_reserve", return_value=True)

    def _ask(self, text, response, pipe=None):
        with self._reserved(), patch(POST, return_value=response) as post:
            reply = (pipe or self.pipe)._reply(text)
        return reply, post

    def test_payload_holds_no_user_or_record_data(self):
        reply, post = self._ask("où je fais une demande d'achat ?", tool_call("find_menu", '{"query": "menu"}'))
        self.assertEqual(reply["kind"], "card")
        offered = self.env["his.mascot.helper"]._offered(self.user)
        tools = [llm.tool_spec(h.name, h.description, h.parameters) for h in offered]
        expected = llm.build_payload(
            self.pipe._system_prompt(), "où je fais une demande d'achat ?", "qwen/qwen4-35b-a3b", 300, tools
        )
        kwargs = post.call_args.kwargs
        self.assertEqual(json.loads(kwargs["data"]), expected)
        card_values = [value for item in reply["lines"] for value in (item["label"], item["value"]) if value]
        _reply, post = self._ask("bonjour, tu vas bien ?", answer({"content": "Oui, merci !"}))
        for call in (kwargs, post.call_args.kwargs):
            sent = " ".join([post.call_args.args[0] if post.call_args.args else "", str(call["headers"]), call["data"]])
            for secret in ("Zoubida", "Distinctname", "distinctlogin", "distinct.example", *card_values):
                self.assertNotIn(secret, sent)
            self.assertFalse(re.search(rf"\b{self.user.id}\b", sent))
            for group in self.user.all_group_ids:
                self.assertNotIn(f'"{group.name}"', sent)
            self.assertNotIn(self.pilot.name, sent)

    def test_off_never_calls(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("his_mascot.llm_enabled", False)
        reply, post = self._ask("où est ma demande", answer({"content": "Hello"}))
        self.assertEqual(reply["kind"], "fallback")
        post.assert_not_called()
        enable_llm(self.env)  # un groupe pilote dont la personne n'est pas
        reply, post = self._ask("où est ma demande", answer({"content": "Hello"}))
        self.assertEqual(reply["kind"], "fallback")
        post.assert_not_called()

    def test_scripted_exact_when_on(self):
        reply, post = self._ask("Bonjour !", answer({"content": "Hello"}))
        self.assertEqual(reply["kind"], "scripted")
        post.assert_not_called()
        reply, post = self._ask("bonjour où est ma demande", answer({"content": "Je regarde avec toi."}))
        self.assertEqual(reply["kind"], "chat")
        post.assert_called_once()
        # un gros mot n'atteint jamais le modele
        reply, post = self._ask(self.env.ref("his_mascot.badword_fr_07").name, answer({"content": "x"}))
        self.assertEqual(reply["kind"], "joke")
        post.assert_not_called()
        self.env["ir.config_parameter"].sudo().set_param("his_mascot.llm_enabled", False)
        reply, post = self._ask("bonjour où est ma demande", answer({"content": "x"}))
        self.assertEqual(reply["kind"], "scripted")
        post.assert_not_called()

    def test_model_failure_keeps_v1_answers(self):
        # le modele en panne (429, delai, limite) : la personne du pilote retrouve les reponses de la V1
        response = answer({"content": "x"})
        response.status_code = 429
        reply, post = self._ask("où je fais une demande de congé ?", response)
        post.assert_called_once()
        self.assertEqual(reply["kind"], "scripted")
        self.assertEqual(reply["text"], self.env.ref("his_mascot.answer_leave").answer)

    def test_route_tool_runs_helper(self):
        reply, _post = self._ask("where are the settings", tool_call("open_my_space", "{}"))
        if "open_my_space" in {h.name for h in self.env["his.mascot.helper"]._offered(self.user)}:
            self.assertEqual(reply["kind"], "card")
        reply, _post = self._ask("where is discuss", tool_call("find_menu", '{"query": "discuss"}'))
        self.assertEqual(reply["kind"], "card")
        self.assertEqual(set(reply), {"kind", "title", "lines", "link"})

    def test_route_validation(self):
        restricted = self.env["res.groups"].create({"name": "Not the user's group (test)"})
        self.env.ref("his_mascot.helper_my_todo").group_ids = restricted
        cases = [
            tool_call("drop_tables", "{}"),
            tool_call("my_todo", "{}"),
            tool_call("find_menu", '{"query": "x", "id": 4}'),
            tool_call("find_menu", json.dumps({"query": "x" * 500})),
            tool_call("find_menu", '{"query": 5}'),
            tool_call("find_menu", "[1]"),
            tool_call("find_menu", '"conge"'),
        ]
        for response in cases:
            with (
                patch.object(type(HELPERS["find_menu"]), "run") as run,
                patch.object(type(HELPERS["my_todo"]), "run") as todo,
            ):
                reply, _post = self._ask("trouve moi un ecran", response)
            self.assertEqual(reply["kind"], "fallback")
            run.assert_not_called()
            todo.assert_not_called()

    def test_reply_controls(self):
        refused = [
            "[[NO_ANSWER]]",
            "Sorry [[NO_ANSWER]]",
            "see https://x.example",
            "go to www.example.com",
            "<b>x</b>",
            "[here](/odoo)",
            f"Allez, {self.env.ref('his_mascot.badword_fr_07').name} !",
            "you have 12 days",
            "عندك ١٢ يوم",
            "۵ روز",
        ]
        for text in refused:
            reply, _post = self._ask("dis moi un truc", answer({"content": text}))
            self.assertEqual(reply["kind"], "fallback", text)
        long_text = "Hello there, nice to meet you. " * 170
        reply, _post = self._ask("dis moi un truc", answer({"content": long_text}))
        self.assertEqual(reply["kind"], "chat")
        self.assertLessEqual(len(reply["text"]), 600)
        self.assertTrue(reply["text"].endswith("."))
        reply, _post = self._ask("ça va ?", answer({"content": "Très bien, merci de demander !"}))
        self.assertEqual(reply, {"kind": "chat", "text": "Très bien, merci de demander !"})

    def _admin_pipe(self, **params):
        admin = self.env.ref("base.user_admin")
        enable_llm(self.env, [admin], **params)
        return self.env["his.mascot.pipeline"].with_user(admin)

    def _count_posts(self, pipe, times):
        with patch(POST, return_value=answer({"content": "Fine."})) as post:
            replies = [pipe._reply("ça va ?")["kind"] for _i in range(times)]
        return replies, post.call_count

    def test_user_hourly_limit(self):
        replies, calls = self._count_posts(self._admin_pipe(user_hourly_limit="2"), 3)
        self.assertEqual((replies, calls), (["chat", "chat", "fallback"], 2))

    def test_daily_cap(self):
        replies, calls = self._count_posts(self._admin_pipe(daily_cap="2"), 3)
        self.assertEqual((replies, calls), (["chat", "chat", "fallback"], 2))

    def test_concurrency_cap(self):
        pipe = self._admin_pipe()
        holders = [self.registry.cursor(), self.registry.cursor()]
        try:
            for slot, cr in enumerate(holders, start=1):
                cr.execute("SELECT pg_try_advisory_xact_lock(%s, %s)", [LOCK_KEY, slot])
                self.assertTrue(cr.fetchone()[0])
            with (
                patch.object(type(self.Usage), "_reserve", return_value=True) as reserve,
                patch(POST, return_value=answer({"content": "Fine."})) as post,
            ):
                self.assertEqual(pipe._reply("ça va ?")["kind"], "fallback")
            post.assert_not_called()
            reserve.assert_not_called()
        finally:
            for cr in holders:
                cr.close()
        self.assertEqual(self._max_id("his_mascot_usage"), self.max_usage)

    def test_nothing_logged(self):
        with self.assertNoLogs("odoo.addons.his_mascot", level="DEBUG"):
            self._ask("ça va mon ami secret ?", answer({"content": "Bien."}))
        # une panne ne journalise que le nom du modele et le motif
        with (
            self.assertLogs("odoo.addons.his_mascot", level="DEBUG") as logs,
            self._reserved(),
            patch(POST, side_effect=requests.Timeout()),
        ):
            self.assertEqual(self.pipe._reply("ça va mon ami secret ?")["kind"], "fallback")
        self.assertEqual(
            [record.getMessage() for record in logs.records],
            [
                "Mascot model ['qwen/qwen4-35b-a3b'] marked down: timeout",
                "Mascot model ['minimaxai/minimax-m3.1-flash'] marked down: timeout",
            ],
        )
        with (
            patch.object(type(HELPERS["find_menu"]), "run", side_effect=ValueError("ami secret")),
            self.assertLogs("odoo.addons.his_mascot", level="DEBUG") as logs,
        ):
            reply, _post = self._ask("ça va mon ami secret ?", tool_call("find_menu", '{"query": "ami secret"}'))
        self.assertEqual(reply["kind"], "fallback")
        self.assertEqual([record.getMessage() for record in logs.records], ["ValueError"])

    def test_helper_count_no_user(self):
        self.assertNotIn("user_id", self.env["his.mascot.helper.count"]._fields)
        self._ask("où est discuss", tool_call("find_menu", '{"query": "discuss"}'))
        self._ask("où est discuss", tool_call("find_menu", '{"query": "discuss"}'))
        with self.registry.cursor() as cr:
            cr.execute("SELECT helper, count FROM his_mascot_helper_count WHERE id > %s", [self.max_count])
            self.assertEqual(cr.fetchall(), [("find_menu", 2)])

    def test_reserve_counts_in_its_own_transaction(self):
        admin = self.env.ref("base.user_admin")
        Usage = self.Usage.with_user(admin)
        self.assertTrue(Usage._reserve(2, 100))
        self.assertTrue(Usage._reserve(2, 100))
        self.assertFalse(Usage._reserve(2, 100))
        with self.registry.cursor() as cr:
            cr.execute("SELECT SUM(count) FROM his_mascot_usage WHERE id > %s", [self.max_usage])
            self.assertEqual(cr.fetchone()[0], 2)
