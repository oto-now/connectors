"""Google Chat joué par le moteur sans réseau : la requête envoyée par chaque écriture, et les refus nommés."""
from __future__ import annotations

import json

import pytest
import yaml
from jsonschema import Draft202012Validator

from engine_fake import Vendor, answer, session
from fabrique.descriptions import CONNECTORS
from oto.connectors import descriptions, engine
from oto.connectors.engine import transport

TOKEN = "ya29.test-token-not-real"
FUNCTIONS = {f["name"]: f for f in yaml.safe_load((CONNECTORS / "google_chat" / "connector.yaml").read_text())["functions"]}
THREAD = "spaces/AAAAAAAAAAA/threads/BBBBBBBBBBB"


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


def _call(vendor: Vendor, function: str, arguments: dict):
    return engine.call(descriptions.load("google_chat"), function, arguments, credential={}, token=TOKEN,
                       session=session(vendor))


def _refused(function: str, arguments: dict, status: int, error: dict) -> engine.Refused:
    with pytest.raises(engine.Refused) as raised:
        _call(Vendor(*[answer(status, {"error": {"code": status, **error}})] * 6), function, arguments)
    return raised.value


def test_a_new_message_never_carries_a_thread():
    vendor = Vendor(answer(200, {"name": "spaces/AAAAAAAAAAA/messages/C.C"}))
    _call(vendor, "post_message", {"space_id": "AAAAAAAAAAA", "text": "Le rapport est prêt."})
    sent = vendor.requests[0]
    assert sent.method == "POST"
    assert sent.url == "https://chat.googleapis.com/v1/spaces/AAAAAAAAAAA/messages"
    assert json.loads(sent.body) == {"text": "Le rapport est prêt."}


def test_a_reply_goes_to_its_thread_or_fails():
    vendor = Vendor(answer(200, {"name": "spaces/AAAAAAAAAAA/messages/C.C"}))
    _call(vendor, "reply_in_thread", {"space_id": "AAAAAAAAAAA", "thread_name": THREAD, "text": "Entendu."})
    sent = vendor.requests[0]
    assert sent.url.endswith("/spaces/AAAAAAAAAAA/messages?messageReplyOption=REPLY_MESSAGE_OR_FAIL")
    assert json.loads(sent.body) == {"text": "Entendu.", "thread": {"name": THREAD}}


@pytest.mark.parametrize("status, error, code", [
    (403, {"message": "disabled", "details": [{"reason": "SERVICE_DISABLED"}]}, "api_not_enabled"),
    (403, {"message": "scopes", "details": [{"reason": "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}]}, "scope_missing"),
    (403, {"message": "The caller does not have permission"}, "permission_missing"),
    (404, {"message": "Google Chat app not found. To create a Chat app, you must turn on the Chat API."}, "chat_app_not_configured"),
    (404, {"message": "Requested entity was not found."}, "not_found"),
])
def test_a_refused_post_is_named(status, error, code):
    assert _refused("post_message", {"space_id": "AAAAAAAAAAA", "text": "x"}, status, error).code == code


@pytest.mark.parametrize("name", list(FUNCTIONS))
def test_a_missing_chat_app_is_named_by_every_function(name):
    error = {"message": "Google Chat app not found. To create a Chat app, you must turn on the Chat API."}
    assert _refused(name, FUNCTIONS[name]["examples"][0]["input"], 404, error).code == "chat_app_not_configured"


@pytest.mark.parametrize("name, code", [
    ("get_space", "space_not_found"), ("list_messages", "space_not_found"), ("get_message", "message_not_found"),
    ("find_direct_message", "direct_message_not_found"),
])
def test_an_unknown_object_keeps_its_own_refusal(name, code):
    error = {"message": "Requested entity was not found."}
    assert _refused(name, FUNCTIONS[name]["examples"][0]["input"], 404, error).code == code


@pytest.mark.parametrize("function, arguments", [
    ("list_messages", {"space_id": "AAAA/messages"}),
    ("get_message", {"space_id": "AAAA", "message_id": ".."}),
    ("find_direct_message", {"user": "ada@example.com"}),
    ("reply_in_thread", {"space_id": "AAAA", "thread_name": "BBBB", "text": "x"}),
    ("post_message", {"space_id": "AAAA", "text": "x" * 4001}),
])
def test_a_malformed_argument_is_refused_by_the_schema(function, arguments):
    """L'hôte juge l'entrée au schéma de la fonction avant tout envoi."""
    assert list(Draft202012Validator(FUNCTIONS[function]["input"]).iter_errors(arguments))


@pytest.mark.parametrize("name", ["post_message", "reply_in_thread"])
def test_every_post_is_confirmed_on_the_space_it_reaches(name):
    function = FUNCTIONS[name]
    assert (function["class"], function["effect"], function["sends"]) == ("sensitive", "send", True)
    assert [read["function"] for read in function["confirm"]["reads"]] == ["get_space"]
    assert "never the people a DIRECT_MESSAGE" in function["confirm"]["summary"]
