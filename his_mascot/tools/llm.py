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
# un catalogue de modeles est bien plus gros qu'une reponse
MAX_LIST_BODY = 2 * 1024 * 1024
CONNECT_TIMEOUT = 3
TEMPERATURE = 0.3
# un modele precis ne repond pas : on passe au suivant
MODEL_LEVEL = ("timeout", "overloaded", "refused")
# tout le fournisseur refuse : le modele suivant echouerait pareil
PROVIDER_LEVEL = ("rate_limited", "key_refused", "unreachable")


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


def _failure(status):
    if status == 429:
        return "rate_limited"
    if status in (401, 403):
        return "key_refused"
    return "overloaded" if status >= 500 else "refused"


def _read(response, deadline, cap):
    """Le corps entier, ou None s'il depasse `cap` ou l'heure limite."""
    body = bytearray()
    # Octet par octet : iter_content(4096) attend 4096 octets ou la fin, et un corps qui goutte le tiendrait
    # indefiniment. shortcut: a single stalled byte (or the headers) can still wait one read `timeout` past
    # the deadline; a hard wall-clock cut needs a thread, which this module does not import.
    for chunk in response.iter_content(1):
        body += chunk
        if len(body) > cap or time.monotonic() > deadline:
            return None
    return bytes(body)


def complete(base_url, api_key, payload, timeout):
    """(resultat, echec). resultat : {"tool": nom, "arguments": dict}, {"text": str} ou None. echec : None si le
    modele a repondu 200 en entier (meme vide ou illisible : il est en vie), sinon un motif de MODEL_LEVEL ou de
    PROVIDER_LEVEL."""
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
    # ConnectTimeout est aussi un Timeout : a tester d'abord
    except requests.ConnectTimeout:
        return None, "unreachable"
    except requests.Timeout:
        return None, "timeout"
    # erreur de connexion, DNS ou TLS : tout le fournisseur, pas un modele
    except (requests.RequestException, ValueError, OSError):
        return None, "unreachable"
    try:
        if response.status_code != 200:
            return None, _failure(response.status_code)
        body = _read(response, deadline, MAX_BODY)
        if body is None:
            return None, "timeout"
        try:
            return _parse(json.loads(body)), None
        # RecursionError : un JSON imbrique 30 000 fois tient dans 64 Ko
        except (ValueError, RecursionError):
            return None, None
    except (requests.RequestException, OSError):
        return None, "timeout"
    finally:
        response.close()


def list_models(base_url, api_key, timeout):
    """Les identifiants de /models, ou None sur toute erreur ou liste vide : un fournisseur sans /models n'est
    jamais puni."""
    deadline = time.monotonic() + timeout
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        response = requests.get(
            base_url.rstrip("/") + "/models",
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
        body = _read(response, deadline, MAX_LIST_BODY)
        data = json.loads(body) if body is not None else None
        models = data.get("data") if isinstance(data, dict) else None
        if not isinstance(models, list):
            return None
        ids = [m.get("id") for m in models if isinstance(m, dict)]
        if not ids or not all(isinstance(i, str) and i for i in ids):
            return None
        return set(ids)
    except (requests.RequestException, ValueError, OSError, RecursionError):
        return None
    finally:
        response.close()
