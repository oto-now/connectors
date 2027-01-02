"""Créer et modifier une tâche Attio par la description seule : `create_task` et `update_task` jouées par le moteur de la
lib (`oto.connectors.engine`) devant un faux tiers (`engine_fake`).

Ce que le client Python ne sait pas dire se juge ici : aucun assigné, plusieurs, un assigné par courriel, une échéance
effacée. La référence d'Attio (POST /v2/tasks) exige les six clés du corps, `null` et `[]` compris ; celle de la
modification (PATCH /v2/tasks/{task_id}) n'en admet que quatre, et un champ absent ne part pas.
"""
from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator

from engine_fake import answer, play, sent
from oto.connectors import descriptions
from oto.connectors.engine import EngineError

BASE = "https://api.attio.com/v2"
TASK = "2b3c4d5e-6f70-4b8c-9d0e-1f2a3b4c5d6e"
MEMBER = {"referenced_actor_type": "workspace-member", "referenced_actor_id": "4d5e6f70-8192-4dae-9f20-3b4c5d6e7f80"}
BY_EMAIL = {"workspace_member_email_address": "ada@example.com"}
RECORD = {"target_object": "companies", "target_record_id": "0f1e2d3c-4b5a-4968-8776-655443322110"}
NEW = {"content": "Send the quote", "deadline": "2027-01-15T17:00:00Z", "assignees": [MEMBER], "linked_records": [RECORD]}


def _accepts(function: str, arguments: dict) -> bool:
    schema = next(f["input"] for f in descriptions.load("attio")["functions"] if f["name"] == function)
    return Draft202012Validator(schema).is_valid(arguments)


def _sent(function: str, arguments: dict) -> dict:
    assert _accepts(function, arguments)
    _, vendor = play(descriptions.load("attio"), function, arguments, answer(200, {"data": {}}), access="key")
    assert len(vendor.requests) == 1
    return sent(vendor.requests[0], BASE)


def test_a_task_is_created_with_the_six_keys_attio_requires():
    request = _sent("create_task", NEW)
    assert (request["method"], request["path"], request["query"]) == ("POST", "/tasks", [])
    assert request["headers"]["authorization"] == "Bearer test-key-not-real"
    assert request["body"] == {"data": {
        "content": "Send the quote", "format": "plaintext", "is_completed": False, "deadline_at": "2027-01-15T17:00:00Z",
        "assignees": [MEMBER], "linked_records": [RECORD]}}


def test_no_deadline_nobody_and_no_record_are_sent_as_such():
    request = _sent("create_task", {"content": "x", "deadline": None, "assignees": [], "linked_records": []})
    assert request["body"] == {"data": {"content": "x", "format": "plaintext", "is_completed": False,
                                        "deadline_at": None, "assignees": [], "linked_records": []}}


@pytest.mark.parametrize("change, data", [
    ({"is_completed": True}, {"is_completed": True}),
    ({"is_completed": False}, {"is_completed": False}),
    ({"deadline": None}, {"deadline_at": None}),
    ({"deadline": "2027-01-15T17:00:00+01:00"}, {"deadline_at": "2027-01-15T17:00:00+01:00"}),
    ({"assignees": [MEMBER, BY_EMAIL]}, {"assignees": [MEMBER, BY_EMAIL]}),
    ({"assignees": []}, {"assignees": []}),
    ({"linked_records": [RECORD, RECORD | {"target_object": "deals"}]},
     {"linked_records": [RECORD, RECORD | {"target_object": "deals"}]}),
], ids=["complete", "reopen", "clear-deadline", "offset", "two-assignees", "nobody", "two-records"])
def test_only_what_is_given_leaves(change, data):
    request = _sent("update_task", {"task_id": TASK, **change})
    assert (request["method"], request["path"]) == ("PATCH", f"/tasks/{TASK}")
    assert request["body"] == {"data": data}


@pytest.mark.parametrize("function, arguments", [
    *[("create_task", {k: v for k, v in NEW.items() if k != absent}) for absent in NEW],
    ("create_task", NEW | {"content": ""}),
    ("create_task", NEW | {"content": "x" * 2001}),
    ("create_task", NEW | {"deadline": "2027-01-15"}),
    ("create_task", NEW | {"deadline": "2027-01-15T17:00:00"}),
    ("create_task", NEW | {"deadline": "tomorrow"}),
    ("create_task", NEW | {"is_completed": True}),
    ("create_task", NEW | {"assignees": [MEMBER | BY_EMAIL]}),
    ("create_task", NEW | {"assignees": [MEMBER | {"referenced_actor_type": "app"}]}),
    ("create_task", NEW | {"assignees": ["ada@example.com"]}),
    ("create_task", NEW | {"linked_records": ["example.com"]}),
    ("create_task", NEW | {"linked_records": [{"target_object": "people"}]}),
    ("update_task", {"task_id": TASK}),
    ("update_task", {"is_completed": True}),
    ("update_task", {"task_id": "t1", "is_completed": True}),
    ("update_task", {"task_id": TASK, "content": "Attio does not change it"}),
    ("update_task", {"task_id": TASK, "is_completed": None}),
])
def test_what_the_schema_refuses(function, arguments):
    """Le schéma d'entrée, que l'hôte valide avant tout envoi."""
    assert not _accepts(function, arguments)


@pytest.mark.parametrize("function, arguments, code", [
    ("create_task", NEW, "linked_object_not_found"),
    ("update_task", {"task_id": TASK, "is_completed": True}, "task_or_object_not_found"),
])
def test_a_404_says_what_is_missing(function, arguments, code):
    body = {"status_code": 404, "type": "invalid_request_error", "code": "not_found", "message": "Object not found."}
    with pytest.raises(EngineError) as refused:
        play(descriptions.load("attio"), function, arguments, answer(404, body), access="key")
    assert refused.value.code == code


def test_the_text_and_the_people_of_a_task_are_personal():
    functions = {f["name"]: f["input"]["properties"] for f in descriptions.load("attio")["functions"]}
    for name in ("create_task", "update_task"):
        assert functions[name]["assignees"]["personal"] is True
        assert "personal" not in json.dumps(functions[name]["linked_records"])
    assert functions["create_task"]["content"]["personal"] is True
