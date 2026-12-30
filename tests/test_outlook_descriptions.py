"""Les descriptions `outlook` et `outlook_calendar`, et les droits de `microsoft` : ce qui part, joué par le moteur Python
contre un faux tiers, sans réseau.

Figés ici : les niveaux et ce qu'ils servent, les classes et les effets, la donnée personnelle, les en-têtes d'identifiants
stables, le contrôle `same_id` d'une lecture, et le refus d'un identifiant à barre avant toute écriture.
"""
from __future__ import annotations

import re

import pytest
from engine_fake import Vendor, answer, sent, session

from fabrique.descriptions import CONNECTORS, load, served
from oto.connectors import descriptions, engine

GRAPH = "https://graph.microsoft.com/"
BASE = f"{GRAPH}v1.0"
SOURCE = {name: load(CONNECTORS / name / "connector.yaml").data for name in ("microsoft", "outlook", "outlook_calendar")}
FUNCTIONS = {name: {f["name"]: f for f in data["functions"]} for name, data in SOURCE.items()}

CLASSES = {
    "outlook": {
        "read": {"get_me", "list_folders", "list_messages", "list_folder_messages", "search_messages", "get_message",
                 "get_message_html",
                 "list_attachments", "get_attachment"},
        "write": {"create_draft", "create_reply_draft", "create_reply_all_draft", "update_draft", "add_attachment",
                  "move_message"},
        "sensitive": {"send_draft", "trash_message"},
    },
    "outlook_calendar": {
        "read": {"get_me", "list_calendars", "list_events", "list_calendar_events", "get_event"},
        "write": set(),
        "sensitive": {"create_event", "create_calendar_event", "update_event", "delete_event"},
    },
}
EFFECTS = {"send_draft": "send", "trash_message": None, "create_event": "send", "create_calendar_event": "send",
           "update_event": "send", "delete_event": "destroy"}
DRAFT = {"subject", "body", "to", "cc", "bcc"}
EVENT = {"subject", "body", "location", "attendees"}
PERSONAL = {
    "outlook": {"list_messages": {"filter"}, "list_folder_messages": {"filter"}, "search_messages": {"query"},
                "get_attachment": {"file_name"}, "create_draft": DRAFT, "update_draft": DRAFT,
                "create_reply_draft": {"text"}, "create_reply_all_draft": {"text"}},
    "outlook_calendar": {"create_event": EVENT, "create_calendar_event": EVENT, "update_event": EVENT},
}
WRITES = [(name, f) for name in CLASSES for f in sorted(CLASSES[name]["write"] | CLASSES[name]["sensitive"])]


def run(connector: str, function: str, arguments: dict, *answers, level: str = "full"):
    vendor = Vendor(*answers)
    result = engine.call(descriptions.load(connector), function, arguments, credential={}, token="tok",
                         access_level=level, session=session(vendor))
    return result, [sent(r, BASE) for r in vendor.requests]


@pytest.mark.parametrize("name", CLASSES)
def test_classes_effects_and_personal_data(name):
    got = {c: {f for f, d in FUNCTIONS[name].items() if d["class"] == c} for c in ("read", "write", "sensitive")}
    assert got == CLASSES[name]
    for function in got["sensitive"]:
        assert FUNCTIONS[name][function].get("effect") == EFFECTS[function]
        assert "summary" in FUNCTIONS[name][function]["confirm"]
    marked = {f: {a for a, s in d["input"]["properties"].items() if s.get("personal")} for f, d in FUNCTIONS[name].items()}
    assert {f: found for f, found in marked.items() if found} == PERSONAL[name]


@pytest.mark.parametrize("name", CLASSES)
def test_the_read_level_serves_the_reads_and_asks_for_no_write(name):
    auth = SOURCE[name]["connector"]["auth"]
    read, full = (auth["access_levels"][level]["scopes"] for level in ("read", "full"))
    assert not any("Write" in scope or "Send" in scope for scope in read)
    assert not any(".All" in scope or ".Shared" in scope for scope in full)
    functions = FUNCTIONS[name].values()
    assert {f["name"] for f in functions if served(f, read, auth["scope_implies"])} == CLASSES[name]["read"]
    assert all(served(f, full, auth["scope_implies"]) for f in functions)


def test_microsoft_asks_for_one_read_scope_and_only_reads():
    auth = SOURCE["microsoft"]["connector"]["auth"]
    assert auth["scopes"] == ["offline_access", "User.Read", f"{GRAPH}Sites.Read.All"] and "access_levels" not in auth
    assert all(f["class"] == "read" and f["call"]["method"] == "GET" for f in FUNCTIONS["microsoft"].values())


def test_every_call_about_a_message_or_an_event_asks_for_immutable_ids():
    without = {"outlook": {"get_me", "list_folders"}, "outlook_calendar": {"get_me", "list_calendars"}}
    for name, functions in without.items():
        asked = {f for f, d in FUNCTIONS[name].items()
                 if 'IdType="ImmutableId"' in d["call"].get("constants", {}).get("headers", {}).get("Prefer", "")}
        assert asked == set(FUNCTIONS[name]) - functions


@pytest.mark.parametrize("name,function,argument,path", [
    ("outlook", "get_message", "message_id", "/me/messages/A%2Fb%3D"),
    ("outlook_calendar", "get_event", "event_id", "/me/events/A%2Fb%3D")])
def test_a_read_encodes_the_slash_and_refuses_another_id(name, function, argument, path):
    result, requests = run(name, function, {argument: "A/b="}, answer(json_body={"id": "A/b=", "subject": "x"}), level="read")
    assert result["subject"] == "x" and requests[0]["path"] == path
    assert requests[0]["headers"]["prefer"] == 'IdType="ImmutableId", outlook.body-content-type="text"'
    for other in ({"id": "other", "subject": "secret"}, {"subject": "secret"}, {"value": [{"id": "A/b="}]}):
        with pytest.raises(engine.Refused) as refused:
            run(name, function, {argument: "A/b="}, answer(json_body=other))
        assert refused.value.code == "identity_mismatch" and "secret" not in str(refused.value)


@pytest.mark.parametrize("name,function", WRITES)
def test_a_write_with_a_slash_in_its_id_sends_nothing(name, function):
    call = FUNCTIONS[name][function]["call"]
    assert "path_slashes" not in call
    if "{" not in call["path"] or "inline_files" in call:
        return
    given = dict(FUNCTIONS[name][function]["examples"][0]["input"])
    argument = call["path"].split("{")[1].split("}")[0]
    with pytest.raises(engine.InvalidArguments, match="must not hold a slash"):
        run(name, function, {**given, argument: "A/b="})


def test_a_search_is_sent_without_filter_order_or_skip():
    result, requests = run("outlook", "search_messages", {"query": '"from:dupont"', "top": 5},
                           answer(json_body={"value": [{"id": "1"}], "@odata.nextLink": f"{BASE}/me/messages?$skip=5"}), level="read")
    assert result["items"] == [{"id": "1"}]
    assert {k for k, _ in requests[0]["query"]} == {"$search", "$top", "$select"}
    assert dict(requests[0]["query"])["$search"] == '"from:dupont"'


def test_a_draft_carries_only_what_is_given():
    to = [{"emailAddress": {"address": "claire.martin@example.com"}}]
    body = {"contentType": "text", "content": "Bonjour"}
    _, requests = run("outlook", "create_draft", {"subject": "Dossier", "body": body, "to": to}, answer(201, {"id": "d1"}))
    assert (requests[0]["method"], requests[0]["path"]) == ("POST", "/me/messages")
    assert requests[0]["body"] == {"subject": "Dossier", "body": body, "toRecipients": to}


@pytest.mark.parametrize("function,action", [("create_reply_draft", "createReply"), ("create_reply_all_draft", "createReplyAll")])
def test_a_reply_is_a_draft_in_one_request(function, action):
    _, requests = run("outlook", function, {"message_id": "m1", "text": "Jeudi"}, answer(201, {"id": "d1"}))
    assert [(r["method"], r["path"], r["body"]) for r in requests] == [
        ("POST", f"/me/messages/m1/{action}", {"comment": "Jeudi"})]


def test_a_draft_is_sent_once_without_a_body():
    result, requests = run("outlook", "send_draft", {"message_id": "d1"}, answer(202))
    assert result == {} and [(r["method"], r["path"], r["body"]) for r in requests] == [("POST", "/me/messages/d1/send", None)]


def test_trash_and_move_never_reach_the_hidden_folders():
    _, requests = run("outlook", "trash_message", {"message_id": "m1"}, answer(201, {"id": "m1"}))
    assert requests[0]["body"] == {"destinationId": "deleteditems"} and requests[0]["path"] == "/me/messages/m1/move"
    pattern = FUNCTIONS["outlook"]["move_message"]["input"]["properties"]["destination"]["pattern"]
    for refused in ("recoverableitemsdeletions", "RecoverableItemsPurges", "deleteditems", "DeletedItems"):
        assert not re.search(pattern, refused)
    for admitted in ("archive", "inbox", "AAMkAGExample01="):
        assert re.search(pattern, admitted)


def test_the_file_joined_is_the_whole_body_and_does_not_come_back():
    function = FUNCTIONS["outlook"]["add_attachment"]
    assert function["call"]["body"] == "file" and function["call"]["inline_files"]["file"]["max_bytes"] == 3 * 1024 * 1024
    assert function["output"]["strip"] == ["contentBytes"]


def test_events_are_read_between_two_instants_earliest_first():
    given = {"start": "2026-10-16T00:00:00+02:00", "end": "2026-10-17T00:00:00+02:00"}
    _, requests = run("outlook_calendar", "list_events", given, answer(json_body={"value": []}), level="read")
    query = dict(requests[0]["query"])
    assert requests[0]["path"] == "/me/calendarView" and query["$orderby"] == "start/dateTime"
    assert (query["startDateTime"], query["endDateTime"]) == (given["start"], given["end"])


def test_an_event_carries_only_what_is_given():
    at = {"dateTime": "2026-10-20T14:00:00", "timeZone": "Europe/Paris"}
    event = {"subject": "Point", "start": at, "end": at}
    _, requests = run("outlook_calendar", "create_event", event, answer(201, {"id": "e1"}))
    assert requests[0]["path"] == "/me/events" and requests[0]["body"] == event
    _, requests = run("outlook_calendar", "update_event", {"event_id": "e1", "location": "Salle 2"}, answer(json_body={"id": "e1"}))
    assert (requests[0]["method"], requests[0]["path"], requests[0]["body"]) == (
        "PATCH", "/me/events/e1", {"location": {"displayName": "Salle 2"}})


@pytest.mark.parametrize("function", ["create_event", "create_calendar_event", "update_event", "delete_event"])
def test_every_event_write_says_that_microsoft_writes_to_the_guests(function):
    described = FUNCTIONS["outlook_calendar"][function]
    assert "Microsoft emails" in described["confirm"]["summary"] and "Microsoft emails" in described["description"]


def test_the_read_level_refuses_a_send_before_any_request():
    with pytest.raises(engine.Refused) as refused:
        run("outlook", "send_draft", {"message_id": "d1"}, level="read")
    assert refused.value.code == "access_level_denied"


def test_a_message_is_read_as_html_for_the_address_behind_its_links():
    html = '<a href="https://www.example.com/x">ici</a>'
    result, requests = run("outlook", "get_message_html", {"message_id": "d1"},
                           answer(json_body={"id": "d1", "body": {"contentType": "html", "content": html}}), level="read")
    assert result["body"]["content"] == html
    assert requests[0]["headers"]["prefer"] == 'IdType="ImmutableId", outlook.body-content-type="html"'
    with pytest.raises(engine.Refused):
        run("outlook", "get_message_html", {"message_id": "d1"}, answer(json_body={"id": "d2"}))


def test_fifty_addresses_at_most_in_a_list():
    lists = [(name, f["name"], a, s) for name in CLASSES for f in SOURCE[name]["functions"]
             for a, s in f["input"]["properties"].items() if a in {"to", "cc", "bcc", "attendees"}]
    assert len(lists) == 9 and all(s["maxItems"] == 50 for *_, s in lists)


# Ce que l'hôte lit et montre avant de demander l'accord, et ce qui part.
@pytest.mark.parametrize("connector, function, reads, shown", [
    ("outlook", "send_draft", ["get_message_html", "list_attachments"],
     {"version", "from", "to", "cc", "bcc", "reply_to", "subject", "body", "attachments"}),
    ("outlook_calendar", "update_event", ["get_event"],
     {"version", "subject", "type", "start", "start_zone", "end", "end_zone", "location", "organizer", "guests"}),
    ("outlook_calendar", "delete_event", ["get_event"],
     {"version", "subject", "type", "start", "start_zone", "end", "end_zone", "location", "organizer", "guests"}),
])
def test_what_is_read_and_shown_before_approval(connector, function, reads, shown):
    data = FUNCTIONS[connector][function]
    declared = data["confirm"]["reads"]
    assert [one["function"] for one in declared] == reads
    assert {name for one in declared for name in one["show"]} == shown


@pytest.mark.parametrize("connector, sending", [
    ("outlook", {"send_draft"}),
    ("outlook_calendar", {"create_event", "create_calendar_event", "update_event", "delete_event"}),
])
def test_every_sensitive_function_says_whether_something_goes_out(connector, sending):
    said = {one["name"]: one.get("sends") for one in FUNCTIONS[connector].values() if one["class"] == "sensitive"}
    assert None not in said.values()
    assert {name for name, sends in said.items() if sends} == sending
