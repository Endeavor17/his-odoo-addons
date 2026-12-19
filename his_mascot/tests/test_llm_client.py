# Part of Odoo. See LICENSE file for full copyright and licensing details.
import ast
import json
import os
import socket
import threading
import time
from unittest.mock import patch

import requests
from odoo.modules.module import get_module_path
from odoo.tests import BaseCase, common, tagged

from ..tools import llm

POST = "odoo.addons.his_mascot.tools.llm.requests.post"
GET = "odoo.addons.his_mascot.tools.llm.requests.get"


class FakeResponse:
    def __init__(self, status=200, body=b"", chunks=None):
        self.status_code = status
        self._chunks = chunks if chunks is not None else [body[i : i + 1000] for i in range(0, len(body), 1000)]
        self.closed = False

    def iter_content(self, chunk_size=1):
        yield from self._chunks

    def close(self):
        self.closed = True


def answer(message):
    return FakeResponse(body=json.dumps({"choices": [{"message": message}]}).encode())


def tool_call(name, arguments):
    return answer(
        {"content": None, "tool_calls": [{"type": "function", "function": {"name": name, "arguments": arguments}}]}
    )


@tagged("post_install", "-at_install")
class TestLlmClient(BaseCase):
    def _complete(self, response, key="k", timeout=8):
        """(resultat, appel) ; le motif d'echec est verifie par _failure."""
        with patch(POST, return_value=response) as post:
            result, _failure = llm.complete("http://llm.invalid/v1/", key, {"model": "m"}, timeout)
        return result, post

    def _failure(self, response, timeout=8):
        with patch(POST, return_value=response):
            return llm.complete("http://llm.invalid/v1/", "k", {"model": "m"}, timeout)

    def test_payload_exact(self):
        TOOL = llm.tool_spec("find_menu", "Find a screen", {"type": "object", "properties": {}})
        self.assertEqual(
            llm.build_payload("sys", "hello", "m", 300, [TOOL]),
            {
                "model": "m",
                "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "hello"}],
                "tools": [TOOL],
                "tool_choice": "auto",
                "max_tokens": 300,
                "temperature": 0.3,
                "stream": False,
            },
        )
        payload = llm.build_payload("sys", "hello", "m", 300, [])
        self.assertNotIn("tools", payload)
        self.assertNotIn("tool_choice", payload)
        self.assertEqual(
            TOOL,
            {
                "type": "function",
                "function": {
                    "name": "find_menu",
                    "description": "Find a screen",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
        )

    def test_module_imports_nothing_from_odoo(self):
        path = os.path.join(get_module_path("his_mascot"), "tools", "llm.py")
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.add((node.module or ".").split(".")[0] or ".")
        self.assertLessEqual(names, {"json", "time", "requests"})

    def test_request_shape(self):
        result, post = self._complete(answer({"content": "Hi"}))
        self.assertEqual(result, {"text": "Hi"})
        args, kwargs = post.call_args
        self.assertEqual((args[0] if args else kwargs["url"]), "http://llm.invalid/v1/chat/completions")
        self.assertEqual(kwargs["headers"], {"Content-Type": "application/json", "Authorization": "Bearer k"})
        self.assertIs(kwargs["allow_redirects"], False)
        self.assertIs(kwargs["stream"], True)
        self.assertEqual(json.loads(kwargs["data"]), {"model": "m"})
        self.assertEqual(kwargs["timeout"], (3, 8))
        _result, post = self._complete(answer({"content": "Hi"}), key="")
        self.assertEqual(post.call_args.kwargs["headers"], {"Content-Type": "application/json"})

    def test_complete_text(self):
        self.assertEqual(self._complete(answer({"content": "  Bonjour !  "}))[0], {"text": "Bonjour !"})
        self.assertIsNone(self._complete(answer({"content": "   "}))[0])

    def test_complete_tool_call(self):
        result = self._complete(tool_call("find_menu", '{"query": "conge"}'))[0]
        self.assertEqual(result, {"tool": "find_menu", "arguments": {"query": "conge"}})
        self.assertEqual(self._complete(tool_call("my_leave", "{}"))[0], {"tool": "my_leave", "arguments": {}})
        self.assertIsNone(self._complete(tool_call("find_menu", "[1]"))[0])
        self.assertIsNone(self._complete(tool_call("find_menu", "not json"))[0])
        self.assertIsNone(self._complete(tool_call("find_menu", '"conge"'))[0])
        self.assertIsNone(self._complete(tool_call("find_menu", {"query": "x"}))[0])
        self.assertIsNone(self._complete(tool_call(None, "{}"))[0])

    def test_complete_errors(self):
        for exc in (requests.Timeout(), requests.ConnectionError()):
            with patch(POST, side_effect=exc):
                self.assertIsNone(llm.complete("http://llm.invalid/v1", "k", {}, 8)[0])
        for status in (301, 401, 429, 500):
            response = answer({"content": "Hi"})
            response.status_code = status
            self.assertIsNone(self._complete(response)[0])
            self.assertTrue(response.closed)

    def test_complete_garbage(self):
        for body in (
            b"<html>busy</html>",
            b"{}",
            b'{"choices": []}',
            b'{"choices": [{"message": {"content": 4}}]}',
            b"[1]",
        ):
            self.assertIsNone(self._complete(FakeResponse(body=body))[0], body)
        # imbrique 30 000 fois : tient sous MAX_BODY, fait deborder la pile de json
        self.assertIsNone(self._complete(FakeResponse(body=b"[" * 30000 + b"]" * 30000))[0])
        huge = json.dumps({"choices": [{"message": {"content": "a" * (llm.MAX_BODY + 10)}}]}).encode()
        self.assertIsNone(self._complete(FakeResponse(body=huge))[0])

    def test_complete_deadline(self):
        def drip():
            while True:
                time.sleep(0.2)
                yield b" "

        start = time.monotonic()
        self.assertIsNone(self._complete(FakeResponse(chunks=drip()), timeout=0.5)[0])
        self.assertLess(time.monotonic() - start, 1.5)

    def test_deadline_on_a_real_socket(self):
        # en-tetes avec Content-Length, puis un octet toutes les 0,2 s : iter_content ne rend la main qu'a 4096 octets
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        stop = threading.Event()

        def drip():
            conn, _addr = listener.accept()
            conn.recv(65536)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 1000\r\n\r\n")
            while not stop.is_set():
                try:
                    conn.sendall(b" ")
                except OSError:
                    break
                time.sleep(0.2)
            conn.close()

        server = threading.Thread(target=drip, daemon=True)
        server.start()
        # le garde-fou des tests d'Odoo porte tout delai a 10 s (et refuse un tuple) : le vrai send, sur 127.0.0.1
        try:
            start = time.monotonic()
            with patch.object(requests.sessions.Session, "send", common._super_send):
                self.assertEqual(
                    llm.complete(f"http://127.0.0.1:{listener.getsockname()[1]}/v1", "", {}, 0.5), (None, "timeout")
                )
            self.assertLess(time.monotonic() - start, 1.5)
        finally:
            stop.set()
            listener.close()

    def test_complete_failure_codes(self):
        for exc, code in (
            (requests.ConnectTimeout(), "unreachable"),
            (requests.ConnectionError(), "unreachable"),
            (requests.exceptions.SSLError(), "unreachable"),
            (requests.ReadTimeout(), "timeout"),
            (requests.Timeout(), "timeout"),
        ):
            with patch(POST, side_effect=exc):
                self.assertEqual(llm.complete("http://llm.invalid/v1", "k", {}, 8), (None, code), exc)
        for status, code in (
            (429, "rate_limited"),
            (401, "key_refused"),
            (403, "key_refused"),
            (503, "overloaded"),
            (500, "overloaded"),
            (404, "refused"),
            (400, "refused"),
            (302, "refused"),
        ):
            self.assertEqual(self._failure(FakeResponse(status=status)), (None, code), status)
        self.assertEqual(self._failure(answer({"content": "Hi"})), ({"text": "Hi"}, None))
        # en vie : la reponse est vide ou illisible, mais elle est arrivee en entier
        self.assertEqual(self._failure(answer({"content": "  "})), (None, None))
        self.assertEqual(self._failure(FakeResponse(body=b"{not json")), (None, None))
        self.assertEqual(self._failure(FakeResponse(body=b" " * (llm.MAX_BODY + 1))), (None, "timeout"))

    def test_list_models(self):
        good = FakeResponse(body=json.dumps({"data": [{"id": "a/b"}, {"id": "c/d"}]}).encode())
        with patch(GET, return_value=good) as get:
            self.assertEqual(llm.list_models("http://llm.invalid/v1/", "k", 10), {"a/b", "c/d"})
        self.assertEqual(get.call_args.args[0], "http://llm.invalid/v1/models")
        self.assertIs(get.call_args.kwargs["allow_redirects"], False)
        self.assertEqual(get.call_args.kwargs["headers"], {"Authorization": "Bearer k"})
        self.assertTrue(good.closed)
        with patch(GET, return_value=FakeResponse(body=b'{"data": [{"id": "a/b"}]}')) as get:
            llm.list_models("http://llm.invalid/v1", "", 10)
        self.assertEqual(get.call_args.kwargs["headers"], {})
        for bad in (
            FakeResponse(status=404),
            FakeResponse(body=b"nope"),
            FakeResponse(body=b'{"data": "x"}'),
            FakeResponse(body=b'{"data": []}'),
            FakeResponse(body=b'{"data": [{"id": 3}]}'),
            FakeResponse(body=b'{"data": [{"id": ""}]}'),
            FakeResponse(body=b'{"data": [{"id": []}]}'),
            FakeResponse(body=b" " * (llm.MAX_LIST_BODY + 1)),
        ):
            with patch(GET, return_value=bad):
                self.assertIsNone(llm.list_models("http://llm.invalid/v1", "k", 10))
        with patch(GET, side_effect=requests.ConnectionError()):
            self.assertIsNone(llm.list_models("http://llm.invalid/v1", "k", 10))
