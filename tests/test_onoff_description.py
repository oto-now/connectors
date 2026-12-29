"""La description `onoff` 1.0.0 et son client (`oto.tools.onoff`) : la même requête, argument absent compris.

Une fonction par méthode du client, sous son nom, avec les arguments que la méthode nomme. Pour chaque fonction, deux
appels : tous ses arguments donnés, puis ses seuls arguments requis ; la requête que le client envoie (verbe, adresse,
query, corps JSON) est celle que la description dit. Les classes et les effets sont figés ici ; aucune fonction ne rend
une adresse signée (enregistrement, messagerie vocale, rapport) ; le client refuse localement, avant tout appel, ce que
le schéma refuse (`NARROWER`).
"""
from __future__ import annotations

import copy
import inspect
import json
import re
from unittest.mock import MagicMock
from urllib.parse import quote

import jsonschema
import pytest
import yaml

from fabrique.descriptions import CONNECTORS, check
from fabrique.typescript import connector_module
from oto.tools.onoff import client as oc
from oto.tools.onoff.client import OnoffClient

ONOFF = CONNECTORS / "onoff" / "connector.yaml"

PHONE = [{"type": "mobile", "phoneNumber": "+33600000000"}, {"phoneNumber": "+33100000000"}]
VALUES = {
    "member_id": "1741183200000-f6e4d2c9b7a3-0002", "number_id": "1715772600000-b9c1d3e5f7a2-0001",
    "call_id": "1715772600000-b9c1d3e5f7a2-0009", "tag_id": "1739291105946-42cc876c85d8-0001",
    "thread_id": "1741183200000-c1d2e3f4a5b6-0003", "contact_id": "1741183200000-a3b7c9d2e4f6-0001",
    "limit": 50, "offset": "1715772601000-c2e4f6a8b1d3-0002", "status": "USED", "country_code": "FR",
    "start_date": "2026-11-01", "end_date": "2026-11-30", "timezone": "Europe/Paris", "search": "+33600000000",
    "phone_numbers": PHONE, "first_name": "Jane", "last_name": "Doe", "email": "jane@example.com",
    "company_name": "Example", "tag_name": "Urgent", "tag_color": "#FF0000", "hidden": True,
}
CLASSES = {
    "read": {"list_members", "get_member", "list_numbers", "get_number", "list_departments", "list_calls",
             "get_call", "list_call_tags", "get_call_tag", "list_messages", "list_thread_messages",
             "list_contacts", "get_contact", "get_statistics"},
    "write": {"create_contact", "create_call_tag", "update_call_tag"},
    "sensitive": {"update_contact"},
}
EFFECTS = {"send": set(), "destroy": {"update_contact"}}
#: What the schema refuses, refused by the client before any call.
NARROWER = [
    ("list_members", {"limit": 0}), ("list_members", {"limit": 101}), ("list_members", {"offset": ""}),
    ("get_member", {"member_id": ".."}), ("get_member", {"member_id": "a/b"}),
    ("list_numbers", {"status": "FREE"}), ("list_numbers", {"status": "USED", "country_code": "fr"}),
    ("list_calls", {"member_id": "1", "start_date": "2026-11-01T00:00:00Z", "end_date": "2026-11-30"}),
    ("list_calls", {"member_id": "1", "start_date": "01/11/2026", "end_date": "2026-11-30"}),
    ("create_contact", {"member_id": "1", "phone_numbers": PHONE}),
    ("create_contact", {"member_id": "1", "first_name": "Jane", "phone_numbers": []}),
    ("create_contact", {"member_id": "1", "first_name": "Jane", "phone_numbers": [{"type": "mobile"}]}),
    ("create_contact", {"member_id": "1", "first_name": "Jane",
                        "phone_numbers": [{"phoneNumber": "+336", "label": "x"}]}),
    ("create_contact", {"member_id": "1", "first_name": "Jane", "phone_numbers": [{"phoneNumber": "call me"}]}),
    ("create_contact", {"member_id": "1", "first_name": "Jane", "phone_numbers": PHONE, "company_name": ""}),
    ("update_contact", {"contact_id": "c", "member_id": "1", "phone_numbers": PHONE}),
    ("create_call_tag", {"tag_name": "Urgent", "tag_color": "red"}),
    ("create_call_tag", {"tag_name": "", "tag_color": "#FF0000"}),
    ("update_call_tag", {"tag_id": "t", "tag_name": "Urgent", "tag_color": "#FF0000", "hidden": "yes"}),
]


def _description() -> dict:
    return copy.deepcopy(yaml.safe_load(ONOFF.read_text(encoding="utf-8")))


def _functions() -> dict[str, dict]:
    return {f["name"]: f for f in _description()["functions"]}


def _answer(body=None):
    r = MagicMock()
    r.status_code = 200
    r.headers = {}
    r.content = b"" if body is None else json.dumps(body).encode()
    r.text = r.content.decode()
    r.json.return_value = copy.deepcopy(body)
    return r


def _sent(name: str, arguments: dict) -> dict:
    client = OnoffClient(api_key="k")
    client.session.request = MagicMock(return_value=_answer())
    getattr(client, name)(**arguments)
    assert client.session.request.call_count == 1, name
    (method, url), kwargs = client.session.request.call_args
    assert kwargs["allow_redirects"] is False and kwargs["timeout"] == oc._HTTP_TIMEOUT
    return {"method": method, "url": url, "query": kwargs.get("params") or {}, "body": kwargs.get("json")}


def _described(function: dict, arguments: dict) -> dict:
    call = function["call"]
    path = re.sub(r"{(\w+)}", lambda m: quote(str(arguments[m.group(1)]), safe=""), call["path"])
    query = {api: arguments[a] for api, a in call.get("query", {}).items() if a in arguments}
    body = None
    if "body" in call:
        body = {api: arguments[a] for api, a in call["body"].items() if a in arguments}
    return {"method": call["method"], "url": oc.BASE_URL + path, "query": query, "body": body}


def _argument_sets(function: dict) -> list[dict]:
    schema = function["input"]
    everything = {a: VALUES[a] for a in schema["properties"]}
    required = {a: VALUES[a] for a in schema.get("required", [])}
    if "anyOf" in schema:
        required.update({a: VALUES[a] for a in schema["anyOf"][0]["required"]})
    sets = [everything] if everything == required else [everything, required]
    for given in sets:
        jsonschema.Draft202012Validator(schema).validate(given)
    return sets


def _cases():
    for name, function in _functions().items():
        for i, given in enumerate(_argument_sets(function)):
            yield pytest.param(name, given, id=f"{name}-{'all' if i == 0 else 'required'}")


def test_description_passes_the_fabrique():
    module = connector_module(check(_description(), ONOFF))
    assert module.generated and module.skipped == []


def test_one_method_per_function_and_nothing_else():
    public = {n for n, _ in inspect.getmembers(OnoffClient, inspect.isfunction) if not n.startswith("_")}
    assert public == set(_functions())


def test_every_method_argument_is_an_argument_of_its_function():
    for name, function in _functions().items():
        arguments = set(inspect.signature(getattr(OnoffClient, name)).parameters) - {"self"}
        assert arguments == set(function["input"]["properties"]), name


@pytest.mark.parametrize("name, given", list(_cases()))
def test_the_client_sends_the_request_the_description_says(name, given):
    assert _sent(name, given) == _described(_functions()[name], given)


def test_examples_send_what_the_description_says():
    for name, function in _functions().items():
        for example in function["examples"]:
            assert _sent(name, example["input"]) == _described(function, example["input"]), (
                name, example["title"])


def test_classes_and_effects_are_frozen():
    by_class = {k: {n for n, f in _functions().items() if f["class"] == k} for k in CLASSES}
    assert by_class == CLASSES
    for name, function in _functions().items():
        assert "act" not in function, name
        assert ("confirm" in function) is (function["class"] == "sensitive"), name
        effect = next((e for e, names in EFFECTS.items() if name in names), None)
        assert function.get("effect") == effect, name


def test_no_function_reaches_a_signed_address():
    for function in _functions().values():
        path = function["call"]["path"]
        assert not path.endswith(("/recording", "/voicemail", "/report")), function["name"]
        assert "file" not in function.get("output", {}), function["name"]


def test_a_person_is_personal():
    for name, function in _functions().items():
        properties = function["input"]["properties"]
        for argument in ("search", "first_name", "last_name", "email"):
            if argument in properties:
                assert properties[argument].get("personal") is True, (name, argument)
        if "phone_numbers" in properties:
            assert properties["phone_numbers"]["items"]["properties"]["phoneNumber"]["personal"] is True, name


@pytest.mark.parametrize("name, given", NARROWER, ids=[f"{n}-{i}" for i, (n, _) in enumerate(NARROWER)])
def test_what_the_schema_refuses_the_client_refuses_before_any_call(name, given):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(_functions()[name]["input"]).validate(given)
    client = OnoffClient(api_key="k")
    client.session.request = MagicMock()
    with pytest.raises((ValueError, TypeError)):
        getattr(client, name)(**given)
    client.session.request.assert_not_called()
