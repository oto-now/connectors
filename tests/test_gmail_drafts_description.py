"""Les brouillons Gmail : `gmail.create_draft` et `gmail.update_draft`, un message construit (`call.message`, règle 31).

Chaque requête est composée ici par la référence des cas communs du message (`tests/test_message_cases.py`), sur la
description de `gmail`, et comparée à une requête enregistrée, au `raw` exact : un brouillon au sujet accentué avec une
pièce jointe, puis les en-têtes de fil d'une réponse. Aucun appel réel.
"""
from __future__ import annotations

import base64
import copy

from fabrique.descriptions import CONNECTORS, load, served
from test_message_cases import reference

GMAIL = load(CONNECTORS / "gmail" / "connector.yaml").data
FUNCTIONS = {function["name"]: function for function in GMAIL["functions"]}
MODIFY = "https://www.googleapis.com/auth/gmail.modify"
FILE_ID = "2f9c1e4a-7b3d-4c8e-9a51-0d6b8e2f3a17"
STORE = {FILE_ID: {"name": "Contrat signé.pdf", "type": "application/pdf", "text": "%PDF-1.7 contrat"}}

DRAFT_MESSAGE = [
    "To: =?UTF-8?B?SMOpbMOobmUgRHVyYW5k?= <helene@acme.example>",
    "Subject: =?UTF-8?B?Q29udHJhdCBzaWduw6kg4oCUIHZlcnNpb24gZMOpZmluaXRpdmU=?=",
    "MIME-Version: 1.0",
    'Content-Type: multipart/mixed; boundary="gmail-test-mixed"',
    "",
    "--gmail-test-mixed",
    "Content-Type: text/plain; charset=UTF-8",
    "Content-Transfer-Encoding: base64",
    "",
    "Qm9uam91ciBIw6lsw6huZSwKClZvaWNpIGxlIGNvbnRyYXQgc2lnbsOpLgo=",
    "--gmail-test-mixed",
    "Content-Type: application/pdf",
    "Content-Disposition: attachment; filename*=UTF-8''Contrat%20sign%C3%A9.pdf",
    "Content-Transfer-Encoding: base64",
    "",
    "JVBERi0xLjcgY29udHJhdA==",
    "--gmail-test-mixed--",
]
DRAFT_RAW = (
    "VG86ID0_VVRGLTg_Qj9TTU9wYk1Pb2JtVWdSSFZ5WVc1az89IDxoZWxlbmVAYWNtZS5leGFtcGxlPg0KU3ViamVjdDogPT9VVEYtOD9CP1EyOXVkSEpo"
    "ZENCemFXZHV3NmtnNG9DVUlIWmxjbk5wYjI0Z1pNT3BabWx1YVhScGRtVT0_PQ0KTUlNRS1WZXJzaW9uOiAxLjANCkNvbnRlbnQtVHlwZTogbXVsdGlw"
    "YXJ0L21peGVkOyBib3VuZGFyeT0iZ21haWwtdGVzdC1taXhlZCINCg0KLS1nbWFpbC10ZXN0LW1peGVkDQpDb250ZW50LVR5cGU6IHRleHQvcGxhaW47"
    "IGNoYXJzZXQ9VVRGLTgNCkNvbnRlbnQtVHJhbnNmZXItRW5jb2Rpbmc6IGJhc2U2NA0KDQpRbTl1YW05MWNpQkl3NmxzdzZodVpTd0tDbFp2YVdOcElH"
    "eGxJR052Ym5SeVlYUWdjMmxuYnNPcExnbz0NCi0tZ21haWwtdGVzdC1taXhlZA0KQ29udGVudC1UeXBlOiBhcHBsaWNhdGlvbi9wZGYNCkNvbnRlbnQt"
    "RGlzcG9zaXRpb246IGF0dGFjaG1lbnQ7IGZpbGVuYW1lKj1VVEYtOCcnQ29udHJhdCUyMHNpZ24lQzMlQTkucGRmDQpDb250ZW50LVRyYW5zZmVyLUVu"
    "Y29kaW5nOiBiYXNlNjQNCg0KSlZCRVJpMHhMamNnWTI5dWRISmhkQT09DQotLWdtYWlsLXRlc3QtbWl4ZWQtLQ0K"
)


def test_a_draft_with_an_accented_subject_and_an_attachment():
    given = {"to": ["Hélène Durand <helene@acme.example>"], "subject": "Contrat signé — version définitive",
             "text": "Bonjour Hélène,\n\nVoici le contrat signé.\n", "attachments": [FILE_ID]}
    got = reference(GMAIL, FUNCTIONS["create_draft"], given, STORE, ["gmail-test-mixed"])
    assert got == {"message": DRAFT_MESSAGE, "consumed": [FILE_ID],
                   "request": {"path": "/users/me/drafts", "query": [], "headers": {},
                               "body": {"message": {"raw": DRAFT_RAW}}}}
    assert base64.urlsafe_b64decode(DRAFT_RAW + "==").decode("utf-8") == "".join(f"{line}\r\n" for line in DRAFT_MESSAGE)


def test_a_reply_carries_its_thread_and_its_threading_headers():
    given = {"thread_id": "18f2a3b4c5d6e7f8", "to": ["jane@acme.example"], "subject": "Re: Planning",
             "in_reply_to": "<CAB1x@mail.acme.example>",
             "references": "<CAA0y@mail.acme.example> <CAB1x@mail.acme.example>", "text": "Thursday suits me."}
    got = reference(GMAIL, FUNCTIONS["create_draft"], given, STORE, [])
    assert got["request"]["body"]["message"]["threadId"] == "18f2a3b4c5d6e7f8"
    assert got["message"][:5] == ["To: jane@acme.example", "Subject: Re: Planning",
                                  "In-Reply-To: <CAB1x@mail.acme.example>", "References: <CAA0y@mail.acme.example>",
                                  " <CAB1x@mail.acme.example>"]
    assert got["request"]["body"]["message"]["raw"] == (
        "VG86IGphbmVAYWNtZS5leGFtcGxlDQpTdWJqZWN0OiBSZTogUGxhbm5pbmcNCkluLVJlcGx5LVRvOiA8Q0FCMXhAbWFpbC5hY21lLmV4YW1wbGU-"
        "DQpSZWZlcmVuY2VzOiA8Q0FBMHlAbWFpbC5hY21lLmV4YW1wbGU-DQogPENBQjF4QG1haWwuYWNtZS5leGFtcGxlPg0KTUlNRS1WZXJzaW9uOiAx"
        "LjANCkNvbnRlbnQtVHlwZTogdGV4dC9wbGFpbjsgY2hhcnNldD1VVEYtOA0KQ29udGVudC1UcmFuc2Zlci1FbmNvZGluZzogYmFzZTY0DQoNClZH"
        "aDFjbk5rWVhrZ2MzVnBkSE1nYldVdQ0K")


def test_update_draft_rewrites_the_draft_at_its_address():
    given = {"draft_id": "r-1234567890123456789", "to": ["jane@acme.example"], "text": "Thursday at 10."}
    got = reference(GMAIL, FUNCTIONS["update_draft"], given, STORE, [])
    assert FUNCTIONS["update_draft"]["call"]["method"] == "PUT"
    assert got["request"]["path"] == "/users/me/drafts/r-1234567890123456789"
    assert list(got["request"]["body"]) == ["message"] and list(got["request"]["body"]["message"]) == ["raw"]


def test_create_draft_and_update_draft_build_the_same_message():
    assert FUNCTIONS["create_draft"]["call"]["message"] == FUNCTIONS["update_draft"]["call"]["message"]
    create = copy.deepcopy(FUNCTIONS["create_draft"]["input"]["properties"])
    update = copy.deepcopy(FUNCTIONS["update_draft"]["input"]["properties"])
    update.pop("draft_id")
    assert create == update


def test_a_draft_is_written_at_level_full_and_sends_nothing():
    implies = GMAIL["connector"]["auth"]["scope_implies"]
    read = GMAIL["connector"]["auth"]["access_levels"]["read"]["scopes"]
    for name in ("create_draft", "update_draft"):
        function = FUNCTIONS[name]
        assert function["class"] == "write" and "confirm" not in function and function["scopes"] == [MODIFY]
        assert not served(function, read, implies)
    assert FUNCTIONS["send_draft"]["class"] == "sensitive" and "confirm" in FUNCTIONS["send_draft"]


def test_sending_or_deleting_a_draft_reads_it_whole_first_with_rights_the_caller_has():
    auth = GMAIL["connector"]["auth"]
    for name in ("send_draft", "delete_draft"):
        function = FUNCTIONS[name]
        [read] = function["confirm"]["reads"]
        assert read["arguments"] == {"draft_id": {"argument": "draft_id"}, "format": {"value": "full"}}, name
        assert [(field["kind"], field["path"]) for field in read["show"].values()] == [
            ("value", "message.id"), ("mail", "message.payload")], name
        target = FUNCTIONS[read["function"]]
        assert "full" in target["input"]["properties"]["format"]["enum"]
        for level in auth["access_levels"].values():
            if served(function, level["scopes"], auth["scope_implies"]):
                assert served(target, level["scopes"], auth["scope_implies"]), name


def test_the_signature_is_read_with_the_read_scope_and_without_the_relay():
    function = FUNCTIONS["list_send_as"]
    assert function["scopes"] == ["https://www.googleapis.com/auth/gmail.readonly"]
    assert function["call"] == {"method": "GET", "path": "/users/me/settings/sendAs"}
    assert function["output"]["items"] == "sendAs"
    assert "signature" in function["output"]["projection"] and "smtpMsa" not in function["output"]["projection"]
    assert "list_send_as" in FUNCTIONS["create_draft"]["description"]
