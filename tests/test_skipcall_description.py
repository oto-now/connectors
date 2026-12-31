"""La description skipcall, jouée par le moteur (`oto.connectors.engine`) contre un faux tiers, sans réseau.

Skipcall n'a pas de client Python : la description est la seule source des requêtes. Ici, ce qu'elle envoie (la clé
en jeton porteur, les listes jointes par des virgules, les filtres d'appels en JSON, les bornes de fenêtre
`startedAt[gte]`/`[lte]`, l'espace de travail en en-tête d'une création, les clés de Skipcall dans le corps), les
classes figées, aucune adresse audio servie, les arguments personnels marqués, et sa table d'erreurs.
"""
from __future__ import annotations

import json

import jsonschema
import pytest

from engine_fake import answer, play, sent
from oto.connectors import descriptions
from oto.connectors.engine import transport

BASE = "https://api-public.skipcall.app"
KEY = "sc_test_key_not_real_0123456789"
WS = "3f2b6c1e-8a4d-4e2f-9b7c-1d2e3f4a5b6c"
WS2 = "4a3c7d2f-9b5e-4f3a-8c8d-2e3f4a5b6c7d"
SEQ = "9b2d4f6a-1c3e-4a5b-8d7f-0e1a2b3c4d5e"
CONTACT = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
TAG = "2c1d0e9f-8a7b-4c6d-9e5f-4a3b2c1d0e9f"

CLASSES = {
    "read": {"get_me", "list_workspaces", "list_workspace_members", "list_users", "list_phone_numbers", "list_tags",
             "list_custom_fields", "list_contacts", "get_contact", "list_contact_notes", "get_contacts_bulk_job",
             "list_tasks", "list_calls", "get_call", "get_call_transcription", "list_call_summaries", "search_calls",
             "list_sequences", "get_sequence", "get_sequence_stats", "list_sequence_contacts", "get_sequence_bulk_job",
             "get_activity_overview", "get_team_performance", "get_call_stats", "get_call_status_distribution",
             "get_tag_distribution"},
    "write": {"create_contact", "update_contact", "upsert_contacts", "add_contact_note", "create_task", "complete_task",
              "update_call_note", "create_sequence", "rename_sequence", "add_sequence_contacts",
              "add_sequence_contacts_bulk", "tag_sequence_contact", "untag_sequence_contact", "unarchive_sequence"},
    "sensitive": {"remove_sequence_contacts", "remove_sequence_contacts_bulk", "archive_sequence"},
}


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


@pytest.fixture(scope="module")
def skipcall() -> dict:
    return descriptions.load("skipcall")


def _functions(description: dict) -> dict:
    return {f["name"]: f for f in description["functions"]}


def _one(description: dict, function: str, arguments: dict, body=None, status: int = 200):
    result, vendor = play(description, function, arguments, answer(status, body if body is not None else {}),
                          credential={"api_key": KEY})
    (request,) = vendor.requests
    return result, sent(request, BASE)


def test_functions_classes_and_effects(skipcall):
    by_class = {k: {n for n, f in _functions(skipcall).items() if f["class"] == k} for k in CLASSES}
    assert by_class == CLASSES
    for name, function in _functions(skipcall).items():
        assert ("confirm" in function) is (function["class"] == "sensitive"), name
        assert function.get("effect") == ("destroy" if function["class"] == "sensitive" else None), name
    connector = skipcall["connector"]
    assert connector["modes"] == ["byo_user", "byo_org"]
    assert connector["probe"] == {"function": "get_me"}
    assert connector["query_arrays"] == "comma"


def test_the_key_is_a_bearer_token(skipcall):
    _, parts = _one(skipcall, "get_me", {}, {"organizationId": WS, "accessLevel": "READ", "workspaces": []})
    assert (parts["method"], parts["path"], parts["query"]) == ("GET", "/v1/me", [])
    assert parts["headers"]["authorization"] == f"Bearer {KEY}"
    assert KEY not in json.dumps(parts["query"])


def test_lists_are_joined_by_commas(skipcall):
    _, parts = _one(skipcall, "list_contacts", {"workspace_ids": [WS, WS2], "ids": [CONTACT], "limit": 100},
                    {"data": [], "total": 0, "page": 1, "limit": 100, "totalPages": 0})
    assert (parts["method"], parts["path"]) == ("GET", "/v1/contacts")
    assert parts["query"] == [["workspaceIds", f"{WS},{WS2}"], ["ids", CONTACT], ["limit", "100"]]


def test_call_filters_and_sort_go_as_json(skipcall):
    filters = {"createdAt": {"op": "between", "from": "2026-12-01", "to": "2026-12-15"}}
    _, parts = _one(skipcall, "list_calls", {"direction": "OUTBOUND", "tag_ids": [TAG], "filters": filters,
                                             "sort": {"orderBy": "createdAt", "order": "asc"}, "page": 2},
                    {"data": [], "total": 0, "page": 2, "limit": 10, "totalPages": 0})
    query = dict(parts["query"])
    assert parts["path"] == "/v1/calls"
    assert json.loads(query["filters"]) == filters
    assert json.loads(query["sort"]) == {"orderBy": "createdAt", "order": "asc"}
    assert (query["tagIds"], query["direction"], query["page"]) == (TAG, "OUTBOUND", "2")


def test_a_window_is_bounded_by_started_at(skipcall):
    _, parts = _one(skipcall, "list_call_summaries", {"started_after": "2026-12-07", "started_before": "2026-12-14",
                                                      "limit": 50}, {"data": [], "limit": 50, "hasMore": False})
    assert parts["path"] == "/v1/calls/summaries"
    assert parts["query"] == [["startedAt[gte]", "2026-12-07"], ["startedAt[lte]", "2026-12-14"], ["limit", "50"]]


def test_search_sends_the_keyword_as_q(skipcall):
    _, parts = _one(skipcall, "search_calls", {"query": "tarif"}, {"data": [], "total": 0, "page": 1, "limit": 10})
    assert (parts["path"], parts["query"]) == ("/v1/calls/search", [["q", "tarif"]])


def test_a_creation_names_its_workspace_in_a_header(skipcall):
    arguments = {"workspace_id": WS, "first_name": "Jane", "last_name": "Doe", "phone_numbers": ["+33639980000"],
                 "company": "Example", "website": "https://example.com", "allow_phone_calls": False,
                 "custom_fields": {"source": "salon"}}
    _, parts = _one(skipcall, "create_contact", arguments, {"id": CONTACT}, status=201)
    assert (parts["method"], parts["path"]) == ("POST", "/v1/contacts")
    assert parts["headers"]["x-workspace-id"] == WS
    assert parts["body"] == {"firstName": "Jane", "lastName": "Doe", "phoneNumbers": ["+33639980000"],
                             "company": "Example", "url": "https://example.com", "allowPhoneCalls": False,
                             "customFields": {"source": "salon"}}


def test_without_workspace_no_header(skipcall):
    _, parts = _one(skipcall, "create_task", {"scheduled_at": "2027-01-06T10:00:00+01:00", "contact_ids": [CONTACT]},
                    {"id": "t-1"}, status=201)
    assert "x-workspace-id" not in parts["headers"]
    assert parts["body"] == {"scheduledAt": "2027-01-06T10:00:00+01:00", "contactIds": [CONTACT]}


def test_an_update_sends_only_what_is_given(skipcall):
    _, parts = _one(skipcall, "update_contact", {"contact_id": CONTACT, "allow_phone_calls": False}, {"id": CONTACT})
    assert (parts["method"], parts["path"], parts["body"]) == (
        "PATCH", f"/v1/contacts/{CONTACT}", {"allowPhoneCalls": False})


def test_an_update_needs_a_field(skipcall):
    schema = _functions(skipcall)["update_contact"]["input"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(schema).validate({"contact_id": CONTACT})


def test_a_bulk_upsert_keeps_skipcall_keys(skipcall):
    rows = [{"firstName": "Jane", "lastName": "Doe", "phoneNumbers": ["+33639980000"], "sequenceId": SEQ},
            {"id": CONTACT, "role": "CEO"}]
    _, parts = _one(skipcall, "upsert_contacts", {"contacts": rows},
                    {"jobId": "job_1", "status": "PENDING", "statusUrl": "/v1/contacts/bulk/job_1"}, status=202)
    assert (parts["method"], parts["path"], parts["body"]) == ("POST", "/v1/contacts/bulk", {"contacts": rows})


def test_removing_from_a_sequence_is_a_delete_with_a_body(skipcall):
    _, parts = _one(skipcall, "remove_sequence_contacts", {"sequence_id": SEQ, "contact_ids": [CONTACT]})
    assert (parts["method"], parts["path"], parts["body"]) == (
        "DELETE", f"/v1/sequences/{SEQ}/contacts", {"contactIds": [CONTACT]})


def test_tagging_a_contact_in_a_sequence(skipcall):
    _, parts = _one(skipcall, "untag_sequence_contact", {"sequence_id": SEQ, "contact_id": CONTACT, "tag_ids": [TAG]},
                    {"tags": []})
    assert (parts["method"], parts["path"], parts["body"]) == (
        "DELETE", f"/v1/sequences/{SEQ}/contacts/{CONTACT}/tags", {"tagIds": [TAG]})


def test_a_boolean_in_the_query_is_written_true(skipcall):
    _, parts = _one(skipcall, "list_tasks", {"unassigned": True, "status": "PENDING"},
                    {"data": [], "total": 0, "page": 1, "limit": 50, "totalPages": 0})
    assert parts["query"] == [["status", "PENDING"], ["unassigned", "true"]]


def test_stats_share_their_filters(skipcall):
    for name, path in (("get_call_stats", "/v1/stats/calls"),
                       ("get_call_status_distribution", "/v1/stats/status-repartition"),
                       ("get_tag_distribution", "/v1/stats/tag-repartition")):
        _, parts = _one(skipcall, name, {"workspace_id": WS, "user_id": CONTACT, "granularity": "day"}, {"data": []})
        assert parts["path"] == path
        assert parts["query"] == [["workspaceId", WS], ["userMembershipId", CONTACT], ["granularity", "day"]]


def test_an_empty_204_is_an_empty_answer(skipcall):
    for name in ("archive_sequence", "unarchive_sequence"):
        result, vendor = play(skipcall, name, {"sequence_id": SEQ}, answer(204), credential={"api_key": KEY})
        (request,) = vendor.requests
        assert result == {} and sent(request, BASE)["path"] == f"/v1/sequences/{SEQ}/{name.split('_')[0]}"


def test_a_window_takes_a_bare_date(skipcall):
    for name in ("list_call_summaries", "get_activity_overview", "get_call_stats"):
        properties = _functions(skipcall)[name]["input"]["properties"]
        for argument in ("started_after", "started_before", "start_date", "end_date"):
            if argument in properties:
                assert "format" not in properties[argument], (name, argument)
                jsonschema.Draft202012Validator(properties[argument]).validate("2026-12-07")


def test_every_example_is_valid_and_plays(skipcall):
    for name, function in _functions(skipcall).items():
        for example in function["examples"]:
            jsonschema.Draft202012Validator(function["input"]).validate(example["input"])
            _one(skipcall, name, example["input"], {"data": []} if "items" in function.get("output", {}) else {})


def test_a_paged_list_keeps_only_its_projection(skipcall):
    paged = {"page", "limit"}
    for name, function in _functions(skipcall).items():
        if paged & set(function["input"]["properties"]):
            assert function["output"]["projection"], name
    result, _ = play(skipcall, "list_calls", {}, answer(200, {"data": [
        {"id": "c-1", "status": "CONNECTED", "userProviderSid": "CA0", "providerConferenceId": "CF0"}],
        "total": 1, "page": 1, "limit": 10, "totalPages": 1}), credential={"api_key": KEY})
    assert result["items"] == [{"id": "c-1", "status": "CONNECTED"}]


def test_no_audio_is_served(skipcall):
    for function in skipcall["functions"]:
        path = function["call"]["path"]
        assert not path.endswith(("/recording", "/audio")), function["name"]
        assert "file" not in function.get("output", {}), function["name"]


def test_a_person_is_personal(skipcall):
    for name, function in _functions(skipcall).items():
        properties = function["input"]["properties"]
        for argument in ("first_name", "last_name", "email", "linkedin_url", "content"):
            if argument in properties:
                assert properties[argument].get("personal") is True, (name, argument)
        if "phone_numbers" in properties:
            assert properties["phone_numbers"]["items"]["personal"] is True, name


@pytest.mark.parametrize("status,code", [(401, "key_refused"), (403, "forbidden"), (404, "not_found"),
                                         (409, "conflict")])
def test_errors(skipcall, status, code):
    with pytest.raises(Exception) as caught:
        _one(skipcall, "get_contact", {"contact_id": CONTACT},
             {"error": {"code": "X", "message": "refused", "status": status}}, status=status)
    assert code in str(getattr(caught.value, "code", "")) + str(caught.value)
