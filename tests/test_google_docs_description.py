"""La description google_docs, jouée par le moteur (`oto.connectors.engine`) contre un faux tiers, sans réseau.

Aucun client Python ne la suit : la description est la seule source des requêtes. Une fonction par test, sur une requête
et une réponse enregistrées : les champs que `get_document` demande (`fields`), le corps exact de chaque
`documents:batchUpdate`, la révision exigée posée sous `writeControl` seulement quand elle est donnée, le refus d'un
fichier Word non converti, et les niveaux d'accès (une écriture n'est pas servie au niveau `read`).
"""
from __future__ import annotations

import jsonschema
import pytest

from engine_fake import Vendor, answer, sent, session
from oto.connectors import descriptions, engine
from oto.connectors.engine import transport

BASE = "https://docs.googleapis.com/v1"
TOKEN = "ya29.test-token-not-real"
DOC = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789AbCdEf"
REVISION = "ALm37BWexampleRevisionId0001"
READ = "https://www.googleapis.com/auth/documents.readonly"
FULL = "https://www.googleapis.com/auth/documents"


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


@pytest.fixture(scope="module")
def docs() -> dict:
    return descriptions.load("google_docs")


def _fn(description: dict, name: str) -> dict:
    return next(f for f in description["functions"] if f["name"] == name)


def _call(description: dict, function: str, arguments: dict, *answers, access_level: str | None = None):
    vendor = Vendor(*(answers or (answer(200, {}),)))
    result = engine.call(description, function, arguments, credential={}, token=TOKEN, session=session(vendor),
                         access_level=access_level)
    return result, vendor


def _one(description: dict, function: str, arguments: dict, body: dict):
    result, vendor = _call(description, function, arguments, answer(200, body))
    (request,) = vendor.requests
    return result, sent(request, BASE)


def _batch_reply(*replies) -> dict:
    return {"documentId": DOC, "replies": list(replies), "writeControl": {"requiredRevisionId": REVISION}}


def test_classes_sides_and_scopes(docs):
    by_name = {f["name"]: f for f in docs["functions"]}
    # `act` absent vaut `false` pour une lecture, `true` sinon (règle 9) : aucune fonction ne le déclare.
    assert all("act" not in f for f in by_name.values())
    assert {name: (f["class"], f["class"] != "read") for name, f in by_name.items()} == {
        "get_document": ("read", False), "insert_text": ("write", True), "replace_all_text": ("write", True),
        "insert_inline_image": ("write", True), "delete_range": ("sensitive", True)}
    assert by_name["delete_range"]["effect"] == "destroy"
    assert "{document_id}" in by_name["delete_range"]["confirm"]["summary"]
    assert by_name["get_document"]["scopes"] == [READ]
    assert all(f["scopes"] == [FULL] for name, f in by_name.items() if name != "get_document")
    auth = docs["connector"]["auth"]
    assert auth["access_levels"]["read"]["scopes"] == [READ, "openid", "email"]
    assert auth["access_levels"]["full"]["scopes"] == [FULL, "openid", "email"]
    assert auth["scope_implies"] == {FULL: [READ]}
    # Les commentaires sont l'affaire de l'API Drive, sur un autre hôte : la description y renvoie.
    summary = docs["connector"]["description"]
    assert "list_comments and reply_comment of google_drive" in summary


def test_get_document_asks_for_the_fields_an_edit_needs(docs):
    body = {"documentId": DOC, "title": "Proposal", "revisionId": REVISION, "body": {"content": [
        {"endIndex": 1},
        {"startIndex": 1, "endIndex": 10, "paragraph": {
            "paragraphStyle": {"namedStyleType": "HEADING_1"},
            "elements": [{"startIndex": 1, "endIndex": 10, "textRun": {"content": "Proposal\n"}}]}},
    ]}}
    result, parts = _one(docs, "get_document", {"document_id": DOC}, body)
    assert (parts["method"], parts["path"]) == ("GET", f"/documents/{DOC}")
    ((name, fields),) = parts["query"]
    assert name == "fields"
    assert fields.startswith("documentId,title,revisionId,body/content(startIndex,endIndex,paragraph(")
    for wanted in ("textRun/content", "paragraphStyle/namedStyleType", "tableRows/tableCells/content(startIndex,endIndex"):
        assert wanted in fields
    assert fields.count("(") == fields.count(")")
    assert parts["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert parts["body"] is None
    assert result == body


def test_insert_text_sends_the_insertions_and_the_required_revision(docs):
    requests = [{"insertText": {"text": " (signed)", "location": {"index": 120}}},
                {"insertText": {"text": "Draft: ", "location": {"index": 1}}}]
    result, parts = _one(docs, "insert_text", {"document_id": DOC, "requests": requests,
                                                "required_revision_id": REVISION}, _batch_reply({}, {}))
    assert (parts["method"], parts["path"], parts["query"]) == ("POST", f"/documents/{DOC}:batchUpdate", [])
    assert parts["body"] == {"requests": requests, "writeControl": {"requiredRevisionId": REVISION}}
    assert result["replies"] == [{}, {}]


def test_insert_text_at_the_end_of_the_body_sends_no_write_control(docs):
    requests = [{"insertText": {"text": "\nNext steps: send the contract.", "endOfSegmentLocation": {}}}]
    _, parts = _one(docs, "insert_text", {"document_id": DOC, "requests": requests}, _batch_reply({}))
    assert parts["body"] == {"requests": requests}


def test_replace_all_text_sends_the_match_case(docs):
    requests = [{"replaceAllText": {"containsText": {"text": "{{client}}", "matchCase": True}, "replaceText": "Acme"}}]
    result, parts = _one(docs, "replace_all_text", {"document_id": DOC, "requests": requests},
                         _batch_reply({"replaceAllText": {"occurrencesChanged": 3}}))
    assert (parts["method"], parts["path"]) == ("POST", f"/documents/{DOC}:batchUpdate")
    assert parts["body"] == {"requests": requests}
    assert result["replies"] == [{"replaceAllText": {"occurrencesChanged": 3}}]


def test_insert_inline_image_sends_the_address_and_the_size(docs):
    requests = [{"insertInlineImage": {"uri": "https://static.example.test/logo.png", "location": {"index": 1},
                                       "objectSize": {"width": {"magnitude": 120, "unit": "PT"}}}}]
    result, parts = _one(docs, "insert_inline_image", {"document_id": DOC, "requests": requests},
                         _batch_reply({"insertInlineImage": {"objectId": "kix.example0001"}}))
    assert (parts["method"], parts["path"]) == ("POST", f"/documents/{DOC}:batchUpdate")
    assert parts["body"] == {"requests": requests}
    assert result["replies"] == [{"insertInlineImage": {"objectId": "kix.example0001"}}]


def test_an_image_google_cannot_fetch_is_named(docs):
    requests = [{"insertInlineImage": {"uri": "https://static.example.test/private.png", "endOfSegmentLocation": {}}}]
    with pytest.raises(engine.Refused) as raised:
        _call(docs, "insert_inline_image", {"document_id": DOC, "requests": requests}, answer(400, {"error": {
            "code": 400, "status": "INVALID_ARGUMENT",
            "message": "Invalid requests[0].insertInlineImage: There was a problem retrieving the image."}}))
    assert raised.value.code == "image_not_retrieved"


def test_delete_range_sends_the_ranges_and_the_required_revision(docs):
    requests = [{"deleteContentRange": {"range": {"startIndex": 45, "endIndex": 112}}}]
    _, parts = _one(docs, "delete_range", {"document_id": DOC, "requests": requests,
                                           "required_revision_id": REVISION}, _batch_reply({}))
    assert (parts["method"], parts["path"]) == ("POST", f"/documents/{DOC}:batchUpdate")
    assert parts["body"] == {"requests": requests, "writeControl": {"requiredRevisionId": REVISION}}


@pytest.mark.parametrize("message", [
    "This operation is not supported for this document",
    "The document must not be an Office file.",
])
def test_a_word_file_not_converted_is_named_with_both_ways_out(docs, message):
    with pytest.raises(engine.Refused) as raised:
        _call(docs, "get_document", {"document_id": DOC},
              answer(400, {"error": {"code": 400, "message": message, "status": "FAILED_PRECONDITION"}}))
    refused = raised.value
    assert refused.code == "office_file_not_supported"
    assert refused.retryable is False and refused.marks_account is None
    text = str(refused)
    assert "convert it to a Google Doc" in text and "new id" in text and "keeps its id" in text


def test_another_bad_request_stays_invalid_request(docs):
    requests = [{"insertText": {"text": "x", "location": {"index": 99999}}}]
    with pytest.raises(engine.Refused) as raised:
        _call(docs, "insert_text", {"document_id": DOC, "requests": requests}, answer(400, {"error": {
            "code": 400, "status": "INVALID_ARGUMENT",
            "message": "Invalid requests[0].insertText: Index 99999 must be less than the end index of the referenced segment, 120."}}))
    assert raised.value.code == "invalid_request"


def test_a_write_is_not_served_at_level_read(docs):
    with pytest.raises(engine.Refused) as raised:
        _call(docs, "insert_text", {"document_id": DOC, "requests": [{"insertText": {"text": "x", "endOfSegmentLocation": {}}}]},
              access_level="read")
    assert raised.value.code == "access_level_denied"
    _, vendor = _call(docs, "get_document", {"document_id": DOC}, answer(200, {"documentId": DOC}), access_level="read")
    assert len(vendor.requests) == 1


def test_the_served_schemas_hold_each_request_to_its_own_kind(docs):
    insert = jsonschema.Draft202012Validator(_fn(docs, "insert_text")["input"])
    at_end = {"insertText": {"text": "x", "endOfSegmentLocation": {}}}
    assert insert.is_valid({"document_id": DOC, "requests": [at_end]})
    assert not insert.is_valid({"document_id": DOC, "requests": [{"insertText": {"text": "x"}}]})
    assert not insert.is_valid({"document_id": DOC, "requests": [
        {"insertText": {"text": "x", "location": {"index": 1}, "endOfSegmentLocation": {}}}]})
    assert not insert.is_valid({"document_id": DOC, "requests": [
        {"deleteContentRange": {"range": {"startIndex": 1, "endIndex": 2}}}]})
    image = jsonschema.Draft202012Validator(_fn(docs, "insert_inline_image")["input"])
    longest = "https://static.example.test/" + "a" * (2048 - len("https://static.example.test/"))
    assert image.is_valid({"document_id": DOC, "requests": [{"insertInlineImage": {"uri": longest, "endOfSegmentLocation": {}}}]})
    assert not image.is_valid({"document_id": DOC, "requests": [
        {"insertInlineImage": {"uri": longest + "a", "endOfSegmentLocation": {}}}]})
    assert not image.is_valid({"document_id": DOC, "requests": [
        {"insertInlineImage": {"uri": "file:///tmp/logo.png", "endOfSegmentLocation": {}}}]})
    replace = jsonschema.Draft202012Validator(_fn(docs, "replace_all_text")["input"])
    assert not replace.is_valid({"document_id": DOC, "requests": [
        {"replaceAllText": {"containsText": {"text": "a"}, "replaceText": "b"}}]}), "matchCase is required"


def _forbidden(reason: str | None, message: str) -> dict:
    error = {"code": 403, "message": message, "status": "PERMISSION_DENIED"}
    if reason:
        error["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason,
                             "domain": "googleapis.com"}]
    return {"error": error}


@pytest.mark.parametrize("reason, message, code, says", [
    ("SERVICE_DISABLED", "Google Docs API has not been used in project 123 before or it is disabled.",
     "api_not_enabled", "not enabled in the Google Cloud project"),
    ("ACCESS_TOKEN_SCOPE_INSUFFICIENT", "Request had insufficient authentication scopes.",
     "scope_missing", "connect again at level full"),
    (None, "The caller does not have permission", "permission_missing", "must share it"),
])
def test_a_403_is_named_by_the_reason_google_gives(docs, reason, message, code, says):
    with pytest.raises(engine.Refused) as raised:
        _call(docs, "get_document", {"document_id": DOC}, answer(403, _forbidden(reason, message)))
    refused = raised.value
    assert refused.code == code and refused.retryable is False
    assert says in str(refused) and "the reason in the response" not in str(refused)
