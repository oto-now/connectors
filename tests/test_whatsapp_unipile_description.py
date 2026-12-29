"""La description `whatsapp_unipile` : elle envoie la requête du client de messagerie, sauf les écarts nommés en tête du
fichier, ne rend aucune adresse ni aucun octet de pièce jointe, et masque ce qui peut porter un numéro de téléphone.

Hors réseau : la session du client est remplacée. Les identifiants sont des formes, jamais de vrais numéros.
"""
from __future__ import annotations

import re
from unittest import mock

import jsonschema
import pytest
import yaml

from fabrique.descriptions import CONNECTORS, check
from oto.tools.unipile import client as unipile_client
from oto.tools.unipile import open_addresses
from oto.tools.unipile.client import UnipileClient

WHATSAPP = CONNECTORS / "whatsapp_unipile" / "connector.yaml"
ACCOUNT = "acc_0"
NUMBER = "33600000000@s.whatsapp.net"
PRIVATE = "111111111111111@lid"
GROUP = "120000000000000001@g.us"
DESCRIPTION = yaml.safe_load(WHATSAPP.read_text(encoding="utf-8"))
FUNCTIONS = {f["name"]: f for f in DESCRIPTION["functions"]}


class _Answer:
    status_code = 200
    ok = True
    headers: dict = {}
    content = b"{}"
    text = "{}"

    def json(self):
        return {"data": []}


def _sent_by_the_client(call) -> tuple:
    sent = []

    def request(self, method, url, **kwargs):
        sent.append((method, url, dict(kwargs.get("params") or {}), kwargs.get("json")))
        return _Answer()

    with mock.patch.object(unipile_client.requests.Session, "request", request):
        call(UnipileClient(api_key="k", account_id=ACCOUNT, provider="WHATSAPP"))
    assert len(sent) == 1
    return sent[0]


def _described(name: str, arguments: dict) -> tuple:
    from urllib.parse import quote

    call = FUNCTIONS[name]["call"]
    path = re.sub(r"{(\w+)}", lambda m: quote(arguments[m[1]], safe=""), call["path"])
    query = {api: arguments[a] for api, a in call.get("query", {}).items() if a in arguments}
    body = {api: arguments[a] for api, a in call["body"].items() if a in arguments} if "body" in call else None
    return call["method"], DESCRIPTION["connector"]["base_url"].format(account_id=ACCOUNT) + path, query, body


def _accepts(name: str, arguments: dict) -> bool:
    return jsonschema.Draft202012Validator(FUNCTIONS[name]["input"]).is_valid(arguments)


def test_the_description_passes_the_fabrique():
    check(DESCRIPTION, WHATSAPP)
    assert set(FUNCTIONS) == {"get_me", "list_chats", "list_chat_messages", "get_chat", "get_person",
                              "find_chats_with_person", "send_message", "start_conversation"}


@pytest.mark.parametrize("name, arguments, call", [
    ("get_me", {}, lambda c: c.get_own_profile()),
    ("list_chat_messages", {"chat_id": NUMBER, "limit": 50}, lambda c: c.list_messages(NUMBER, limit=50)),
    ("list_chat_messages", {"chat_id": "a/b", "limit": 50}, lambda c: c.list_messages("a/b", limit=50)),
    ("send_message", {"chat_id": NUMBER, "text": "Hi"}, lambda c: c.send_message("Hi", chat_id=NUMBER)),
])
def test_a_function_sends_the_request_of_the_client(name, arguments, call):
    assert _accepts(name, arguments)
    assert _described(name, arguments) == _sent_by_the_client(call)


def test_the_groups_are_left_out_where_the_client_lists_them():
    method, url, params, body = _sent_by_the_client(lambda c: c.list_chats(limit=20))
    assert _described("list_chats", {"type": "1to1", "limit": 20}) == (method, url, params | {"type": "1to1"}, body)
    assert not _accepts("list_chats", {"limit": 20})
    assert not _accepts("list_chats", {"type": "group"})
    for name, more in (("list_chat_messages", {}), ("get_chat", {}), ("send_message", {"text": "Hi"})):
        for chat_id in (GROUP, f"{GROUP} ", f"{GROUP}\n", GROUP.upper(), "status@broadcast", "120000000000000001@newsletter",
                        f"{NUMBER}\n", "9f8eAbC1dEf2\n", f"{NUMBER},{PRIVATE}", "", " ", ".", ".."):
            assert not _accepts(name, {"chat_id": chat_id, **more}), repr(chat_id)
        for chat_id in (NUMBER, PRIVATE, "9f8eAbC1dEf2", "a/b"):
            assert _accepts(name, {"chat_id": chat_id, **more})


def test_a_new_conversation_names_one_person_where_the_client_sends_a_list_of_one():
    method, url, params, body = _sent_by_the_client(lambda c: c.send_message("Hi", attendee_id=NUMBER))
    assert body == {"users_ids": [NUMBER], "text": "Hi"}
    assert _described("start_conversation", {"user_id": NUMBER, "text": "Hi"}) == (
        method, url, params, {"users_ids": NUMBER, "text": "Hi"})


def test_no_cursor_is_offered():
    for name in ("list_chats", "list_chat_messages"):
        assert "cursor" not in FUNCTIONS[name]["input"]["properties"]
        assert FUNCTIONS[name]["call"]["query"]["offset"] == "offset"
        assert "pagination" not in FUNCTIONS[name]


def test_the_page_whatsapp_refuses_is_refused_before_any_call():
    assert _accepts("list_chats", {"type": "1to1", "limit": 100})
    assert not _accepts("list_chats", {"type": "1to1", "limit": 101})
    assert not _accepts("list_chats", {"type": "1to1", "limit": 0})


def test_whatever_can_hold_a_phone_number_or_a_text_is_personal():
    personal = {(f, a) for f, fn in FUNCTIONS.items() for a, s in fn["input"]["properties"].items() if s.get("personal")}
    assert personal == {("list_chat_messages", "chat_id"), ("get_chat", "chat_id"), ("get_person", "user_id"),
                        ("find_chats_with_person", "user_id"), ("send_message", "chat_id"), ("send_message", "text"),
                        ("start_conversation", "user_id"), ("start_conversation", "phone_number"), ("start_conversation", "text")}


@pytest.mark.parametrize("user_id, accepted", [
    (NUMBER, True), (PRIVATE, True), ("33600000000:12@s.whatsapp.net", True),
    (GROUP, False), ("33600000000", False), ("+33600000000@s.whatsapp.net", False), ("Jane Doe", False),
    ("33600000000@s.whatsapp.net,33600000001@s.whatsapp.net", False), (f"{NUMBER}/../x", False), ("", False), (f"{NUMBER}\n", False),
])
def test_a_new_conversation_goes_to_one_person_never_to_a_group(user_id, accepted):
    assert _accepts("start_conversation", {"user_id": user_id, "phone_number": "+33600000000", "text": "Hi"}) is accepted


def test_both_sends_are_confirmed_with_who_and_what():
    for name, who in (("send_message", "{chat_id}"), ("start_conversation", "{user_id}")):
        function = FUNCTIONS[name]
        assert (function["class"], function["effect"]) == ("sensitive", "send")
        assert who in function["confirm"]["summary"] and "{text}" in function["confirm"]["summary"]
        assert "never send again before checking" in " ".join(function["description"].split())
        assert not _accepts(name, {who.strip("{}"): NUMBER, "text": "  \n "})


def test_who_receives_is_read_before_the_approval():
    [chat] = FUNCTIONS["send_message"]["confirm"]["reads"]
    assert (chat["function"], chat["require"][0]["path"], chat["require"][0]["equals"]) == ("get_chat", "is_group", False)
    person, before = FUNCTIONS["start_conversation"]["confirm"]["reads"]
    assert (person["function"], person["require"][0]["same_number_as"]) == ("get_person", "phone_number")
    assert before["function"] == "find_chats_with_person" and before["show"]["before"]["fields"] == ["id", "has_history"]


def test_the_compared_number_is_in_international_form_and_does_not_leave():
    for number in ("33600000000", "0600000000", "0033600000000", "+33 6 00 00 00 00", ""):
        assert not _accepts("start_conversation", {"user_id": NUMBER, "phone_number": number, "text": "Hi"}), number
    assert not _accepts("start_conversation", {"user_id": NUMBER, "text": "Hi"})
    assert _described("start_conversation", {"user_id": NUMBER, "phone_number": "+33600000000", "text": "Hi"})[3] == {
        "users_ids": NUMBER, "text": "Hi"}


def test_an_account_is_never_shared_and_its_sends_are_limited():
    connector = DESCRIPTION["connector"]
    assert connector["accounts_never_shared"] is True
    assert connector["send_limits"] == {"interval_s": 20, "kinds": {
        "reply": {"per_day": 40, "per_target_per_day": 20}, "new_conversation": {"per_day": 3, "after_link_h": 24}}}
    assert FUNCTIONS["send_message"]["send"] == {"kind": "reply", "target": "chat_id"}
    assert FUNCTIONS["start_conversation"]["send"] == {"kind": "new_conversation", "target": "user_id"}


def test_a_failure_that_may_have_sent_is_never_retryable():
    error, = (e for e in DESCRIPTION["connector"]["errors"] if e["code"] == "upstream_unavailable")
    assert error["retryable"] is False


def _keys(node) -> set[str]:
    if isinstance(node, list):
        return set().union(*map(_keys, node)) if node else set()
    return set(node) | _keys(list(node.values())) if isinstance(node, dict) else set()


@pytest.mark.parametrize("name", ["list_chats", "list_chat_messages"])
def test_no_picture_nor_attachment_address_or_bytes_reaches_the_agent(name):
    output = FUNCTIONS[name]["output"]
    records = output["sample"]["data"]
    assert {"public_picture_url", "url", "content"} <= _keys(records)
    for path in output["strip"]:
        open_addresses.drop(records, path.split("."))
    left = _keys(records)
    assert not left & {"public_picture_url", "image_url", "url", "content"}
    assert {"attachments", "text", "display_name", "type"} <= left


def test_the_person_is_read_at_the_address_of_the_client_without_its_sections():
    method, url, params, body = _sent_by_the_client(lambda c: c._request("GET", c._acct(f"/users/{NUMBER}")))
    assert _described("get_person", {"user_id": NUMBER}) == (method, url.replace("@", "%40"), params, body)


def test_a_conversation_read_alone_is_the_one_asked_for_and_holds_no_message():
    function = FUNCTIONS["get_chat"]
    assert function["expect"] == [{"kind": "same_id", "refusal": "identity_mismatch", "argument": "chat_id",
                                   "paths": ["id"], "type": {"path": "object", "equals": "Chat"}}]
    kept = function["output"]["projection"]
    assert {"is_group", "user", "name"} <= set(kept)
    assert not {"last_message", "participants", "public_picture_url"} & set(kept)


def test_one_record_read_alone_is_checked_against_the_id_asked_for():
    """Une personne demandée par son numéro peut revenir sous son identifiant `@lid`, et `public_identifier` porte le
    numéro sans suffixe : `same_id` refuserait un vrai usage. L'agent et le récapitulatif comparent le numéro."""
    alone = {name for name, f in FUNCTIONS.items() if re.search(r"/{\w+}$", f["call"]["path"])}
    assert alone == {"get_chat", "get_person"}
    assert {name for name in alone if "expect" not in FUNCTIONS[name]} == {"get_person"}
    assert "compare the number" in " ".join(FUNCTIONS["get_person"]["description"].split())


def test_a_person_is_read_by_the_same_id_as_a_first_message():
    first = FUNCTIONS["start_conversation"]["input"]["properties"]["user_id"]
    for name in ("get_person", "find_chats_with_person"):
        assert FUNCTIONS[name]["input"]["properties"]["user_id"] == first


def test_a_conversation_without_messages_is_not_said_to_be_an_exchange():
    said = " ".join(FUNCTIONS["find_chats_with_person"]["description"].split())
    assert "Only has_history: true says that messages were already exchanged" in said and "may be the first one" in said


def test_only_standard_accounts_are_said_to_be_accepted():
    assert " ".join(DESCRIPTION["connector"]["description"].split()).endswith(
        "Only standard WhatsApp accounts are accepted, not WhatsApp Business accounts.")
