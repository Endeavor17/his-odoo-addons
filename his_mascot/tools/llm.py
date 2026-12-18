# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Appel d'un modele compatible OpenAI (/chat/completions, champ `tools`).

Aucun import d'Odoo, rien d'autre que json, time et requests (un test le verifie). Ne leve jamais, ne
journalise jamais : le texte tape et la reponse ne doivent laisser aucune trace.
"""

import json
import time

import requests

SENTINEL = "[[NO_ANSWER]]"
MAX_BODY = 65536
CONNECT_TIMEOUT = 3
TEMPERATURE = 0.3


def tool_spec(name, description, parameters):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}


def build_payload(system_prompt, user_text, model, max_tokens, tools):
    # Rien d'autre : ni champ `user`, ni historique, ni metadonnees.
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_text}],
        "max_tokens": max_tokens,
        "temperature": TEMPERATURE,
        "stream": False,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    return payload


def _parse(data):
    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return None
    message = choices[0].get("message")
    if not isinstance(message, dict):
        return None
    calls = message.get("tool_calls")
    if isinstance(calls, list) and calls:
        # seul le premier appel compte : un message, une aide
        function = calls[0].get("function") if isinstance(calls[0], dict) else None
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            return None
        arguments = function.get("arguments")
        if not isinstance(arguments, str):
            return None
        arguments = json.loads(arguments) if arguments.strip() else {}
        return {"tool": function["name"], "arguments": arguments} if isinstance(arguments, dict) else None
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return {"text": content.strip()}
    return None


def complete(base_url, api_key, payload, timeout):
    """{"tool": nom, "arguments": dict}, {"text": str}, ou None sur toute erreur."""
    deadline = time.monotonic() + timeout
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        response = requests.post(
            base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload),
            headers=headers,
            timeout=(min(CONNECT_TIMEOUT, timeout), timeout),
            stream=True,
            allow_redirects=False,
        )
    except (requests.RequestException, ValueError, OSError):
        return None
    try:
        if response.status_code != 200:
            return None
        body = bytearray()
        # Octet par octet : iter_content(4096) attend 4096 octets ou la fin, et un corps qui goutte le tiendrait
        # indefiniment. shortcut: a single stalled byte (or the headers) can still wait one read `timeout` past
        # the deadline; a hard wall-clock cut needs a thread, which this module does not import.
        for chunk in response.iter_content(1):
            body += chunk
            if len(body) > MAX_BODY or time.monotonic() > deadline:
                return None
        return _parse(json.loads(bytes(body)))
    # RecursionError : un JSON imbrique 30 000 fois tient dans 64 Ko
    except (requests.RequestException, ValueError, OSError, RecursionError):
        return None
    finally:
        response.close()
