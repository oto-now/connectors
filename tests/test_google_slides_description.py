"""La description google_slides, jouée par le moteur (`oto.connectors.engine`) contre un faux tiers, sans réseau.

Le client Python `oto.tools.google.slides` (compte de service, decks bâtis sur des gabarits) n'est pas suivi : la
description est la seule source des requêtes. Une fonction par test, sur une requête et une réponse enregistrées : les
champs que `get_presentation` demande (`fields`, sans l'adresse d'une image), le corps exact de chaque
`presentations:batchUpdate`, la révision exigée posée sous `writeControl` seulement quand elle est donnée, et les
niveaux d'accès (une écriture n'est pas servie au niveau `read`).
"""
from __future__ import annotations

import jsonschema
import pytest

from engine_fake import Vendor, answer, sent, session
from oto.connectors import descriptions, engine
from oto.connectors.engine import transport

BASE = "https://slides.googleapis.com/v1"
TOKEN = "ya29.test-token-not-real"
DECK = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789AbCdEf"
REVISION = "ALm37BWexampleRevisionId0001"
SLIDE = "g2a1b3c4d5e_0_12"
SHAPE = "g2a1b3c4d5e_0_13"
READ = "https://www.googleapis.com/auth/presentations.readonly"
FULL = "https://www.googleapis.com/auth/presentations"


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


@pytest.fixture(scope="module")
def slides() -> dict:
    return descriptions.load("google_slides")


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
    return {"presentationId": DECK, "replies": list(replies), "writeControl": {"requiredRevisionId": REVISION}}


def test_classes_sides_and_scopes(slides):
    by_name = {f["name"]: f for f in slides["functions"]}
    # `act` absent vaut `false` pour une lecture, `true` sinon (règle 9) : aucune fonction ne le déclare.
    assert all("act" not in f for f in by_name.values())
    assert {name: f["class"] for name, f in by_name.items()} == {
        "get_presentation": "read", "replace_all_text": "write", "insert_text": "write", "delete_text": "sensitive",
        "add_slide": "write", "duplicate_slide": "write", "delete_object": "sensitive"}
    for name in ("delete_text", "delete_object"):
        assert by_name[name]["effect"] == "destroy"
        assert "{presentation_id}" in by_name[name]["confirm"]["summary"]
    assert by_name["get_presentation"]["scopes"] == [READ]
    assert all(f["scopes"] == [FULL] for name, f in by_name.items() if name != "get_presentation")
    auth = slides["connector"]["auth"]
    assert auth["access_levels"]["read"]["scopes"] == [READ, "openid", "email"]
    assert auth["access_levels"]["full"]["scopes"] == [FULL, "openid", "email"]
    assert auth["scope_implies"] == {FULL: [READ]}
    # Les commentaires sont l'affaire de l'API Drive, sur un autre hôte : la description y renvoie.
    assert "list_comments and reply_comment of google_drive" in slides["connector"]["description"]


def test_get_presentation_asks_for_the_fields_an_edit_needs_and_never_an_image_address(slides):
    body = {"presentationId": DECK, "title": "Quarterly review", "revisionId": REVISION, "slides": [
        {"objectId": SLIDE, "slideProperties": {"layoutObjectId": "g2a1b3c4d5e_0_1"}, "pageElements": [
            {"objectId": SHAPE, "shape": {"shapeType": "TEXT_BOX", "placeholder": {"type": "TITLE"}, "text": {
                "textElements": [{"endIndex": 7, "textRun": {"content": "Review\n"}}]}}},
        ]},
    ], "layouts": [{"objectId": "g2a1b3c4d5e_0_1", "layoutProperties": {"name": "TITLE_AND_BODY"}}]}
    result, parts = _one(slides, "get_presentation", {"presentation_id": DECK}, body)
    assert (parts["method"], parts["path"]) == ("GET", f"/presentations/{DECK}")
    ((name, fields),) = parts["query"]
    assert name == "fields"
    assert fields.startswith("presentationId,title,revisionId,slides(objectId,")
    for wanted in ("textRun/content", "placeholder(type,index)", "speakerNotesObjectId",
                   "tableRows/tableCells(location,", "elementGroup/children(", "layouts(objectId,layoutProperties"):
        assert wanted in fields, wanted
    # L'adresse d'une image ouvre l'image au nom de l'appelant : jamais demandée.
    assert "image" not in fields and "contentUrl" not in fields
    assert fields.count("(") == fields.count(")")
    assert parts["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert parts["body"] is None
    assert result == body


def test_replace_all_text_sends_the_match_case_and_the_slides(slides):
    requests = [{"replaceAllText": {"containsText": {"text": "{{client}}", "matchCase": True}, "replaceText": "Acme"}},
                {"replaceAllText": {"containsText": {"text": "draft", "matchCase": False}, "replaceText": "final",
                                    "pageObjectIds": [SLIDE]}}]
    result, parts = _one(slides, "replace_all_text", {"presentation_id": DECK, "requests": requests},
                         _batch_reply({"replaceAllText": {"occurrencesChanged": 3}}, {}))
    assert (parts["method"], parts["path"], parts["query"]) == ("POST", f"/presentations/{DECK}:batchUpdate", [])
    assert parts["body"] == {"requests": requests}
    assert result["replies"] == [{"replaceAllText": {"occurrencesChanged": 3}}, {}]


def test_insert_text_sends_the_insertions_and_the_required_revision(slides):
    requests = [{"insertText": {"objectId": SHAPE, "text": "Next steps\n", "insertionIndex": 0}},
                {"insertText": {"objectId": "g2a1b3c4d5e_0_20", "text": "42",
                                "cellLocation": {"rowIndex": 1, "columnIndex": 2}}}]
    _, parts = _one(slides, "insert_text", {"presentation_id": DECK, "requests": requests,
                                            "required_revision_id": REVISION}, _batch_reply({}, {}))
    assert (parts["method"], parts["path"]) == ("POST", f"/presentations/{DECK}:batchUpdate")
    assert parts["body"] == {"requests": requests, "writeControl": {"requiredRevisionId": REVISION}}


def test_insert_text_without_a_revision_sends_no_write_control(slides):
    requests = [{"insertText": {"objectId": SHAPE, "text": "x"}}]
    _, parts = _one(slides, "insert_text", {"presentation_id": DECK, "requests": requests}, _batch_reply({}))
    assert parts["body"] == {"requests": requests}


def test_delete_text_sends_the_ranges_and_the_required_revision(slides):
    requests = [{"deleteText": {"objectId": SHAPE, "textRange": {"type": "FIXED_RANGE", "startIndex": 12,
                                                                  "endIndex": 45}}},
                {"deleteText": {"objectId": SHAPE, "textRange": {"type": "ALL"}}}]
    _, parts = _one(slides, "delete_text", {"presentation_id": DECK, "requests": requests,
                                            "required_revision_id": REVISION}, _batch_reply({}, {}))
    assert (parts["method"], parts["path"]) == ("POST", f"/presentations/{DECK}:batchUpdate")
    assert parts["body"] == {"requests": requests, "writeControl": {"requiredRevisionId": REVISION}}


def test_add_slide_and_duplicate_slide_send_their_request_and_give_the_new_ids(slides):
    requests = [{"createSlide": {"insertionIndex": 2, "slideLayoutReference": {"predefinedLayout": "TITLE_AND_BODY"}}}]
    result, parts = _one(slides, "add_slide", {"presentation_id": DECK, "requests": requests},
                         _batch_reply({"createSlide": {"objectId": "SLIDES_API0001_0"}}))
    assert (parts["method"], parts["path"]) == ("POST", f"/presentations/{DECK}:batchUpdate")
    assert parts["body"] == {"requests": requests}
    assert result["replies"] == [{"createSlide": {"objectId": "SLIDES_API0001_0"}}]
    requests = [{"duplicateObject": {"objectId": SLIDE}}]
    result, parts = _one(slides, "duplicate_slide", {"presentation_id": DECK, "requests": requests},
                         _batch_reply({"duplicateObject": {"objectId": "SLIDES_API0002_0"}}))
    assert parts["body"] == {"requests": requests}
    assert result["replies"] == [{"duplicateObject": {"objectId": "SLIDES_API0002_0"}}]


def test_delete_object_sends_the_ids_and_the_required_revision(slides):
    requests = [{"deleteObject": {"objectId": SLIDE}}, {"deleteObject": {"objectId": "g2a1b3c4d5e_0_30"}}]
    _, parts = _one(slides, "delete_object", {"presentation_id": DECK, "requests": requests,
                                              "required_revision_id": REVISION}, _batch_reply({}, {}))
    assert (parts["method"], parts["path"]) == ("POST", f"/presentations/{DECK}:batchUpdate")
    assert parts["body"] == {"requests": requests, "writeControl": {"requiredRevisionId": REVISION}}


@pytest.mark.parametrize("message", [
    "This operation is not supported for this document",
    "The presentation must not be an Office file.",
])
def test_a_powerpoint_file_not_converted_is_named_with_both_ways_out(slides, message):
    with pytest.raises(engine.Refused) as raised:
        _call(slides, "get_presentation", {"presentation_id": DECK},
              answer(400, {"error": {"code": 400, "message": message, "status": "FAILED_PRECONDITION"}}))
    refused = raised.value
    assert refused.code == "office_file_not_supported"
    assert refused.retryable is False and refused.marks_account is None
    text = str(refused)
    assert "convert it to Google Slides" in text and "new id" in text and "keeps its id" in text


def test_another_bad_request_stays_invalid_request(slides):
    requests = [{"insertText": {"objectId": SHAPE, "text": "x", "insertionIndex": 999}}]
    with pytest.raises(engine.Refused) as raised:
        _call(slides, "insert_text", {"presentation_id": DECK, "requests": requests}, answer(400, {"error": {
            "code": 400, "status": "INVALID_ARGUMENT",
            "message": "Invalid requests[0].insertText: The insertion index must be inside the bounds of an existing text."}}))
    refused = raised.value
    assert refused.code == "invalid_request" and refused.retryable is False


def test_a_write_is_not_served_at_level_read(slides):
    with pytest.raises(engine.Refused) as raised:
        _call(slides, "replace_all_text", {"presentation_id": DECK, "requests": [
            {"replaceAllText": {"containsText": {"text": "a", "matchCase": True}, "replaceText": "b"}}]},
              access_level="read")
    assert raised.value.code == "access_level_denied"
    _, vendor = _call(slides, "get_presentation", {"presentation_id": DECK}, answer(200, {"presentationId": DECK}),
                      access_level="read")
    assert len(vendor.requests) == 1


def test_the_served_schemas_hold_each_request_to_its_own_kind(slides):
    insert = jsonschema.Draft202012Validator(_fn(slides, "insert_text")["input"])
    assert insert.is_valid({"presentation_id": DECK, "requests": [{"insertText": {"objectId": SHAPE, "text": "x"}}]})
    assert not insert.is_valid({"presentation_id": DECK, "requests": [{"insertText": {"text": "x"}}]})
    assert not insert.is_valid({"presentation_id": DECK, "requests": [
        {"deleteText": {"objectId": SHAPE, "textRange": {"type": "ALL"}}}]}), "a delete is not an insertion"
    replace = jsonschema.Draft202012Validator(_fn(slides, "replace_all_text")["input"])
    assert not replace.is_valid({"presentation_id": DECK, "requests": [
        {"replaceAllText": {"containsText": {"text": "a"}, "replaceText": "b"}}]}), "matchCase is required"
    delete = jsonschema.Draft202012Validator(_fn(slides, "delete_text")["input"])

    def ranged(text_range: dict) -> bool:
        return delete.is_valid({"presentation_id": DECK, "requests": [
            {"deleteText": {"objectId": SHAPE, "textRange": text_range}}]})

    assert ranged({"type": "ALL"})
    assert ranged({"type": "FIXED_RANGE", "startIndex": 0, "endIndex": 4})
    assert ranged({"type": "FROM_START_INDEX", "startIndex": 3})
    assert not ranged({"type": "ALL", "startIndex": 3})
    assert not ranged({"type": "FIXED_RANGE", "startIndex": 0})
    assert not ranged({"type": "FROM_START_INDEX", "startIndex": 3, "endIndex": 4})
    assert not ranged({"startIndex": 0, "endIndex": 4})
    add = jsonschema.Draft202012Validator(_fn(slides, "add_slide")["input"])

    def created(create_slide: dict) -> bool:
        return add.is_valid({"presentation_id": DECK, "requests": [{"createSlide": create_slide}]})

    assert created({})
    assert created({"objectId": "slide_next_steps", "slideLayoutReference": {"layoutId": "g2a1b3c4d5e_0_1"}})
    assert not created({"objectId": "abc"}), "an objectId has 5 characters at least"
    assert not created({"slideLayoutReference": {"layoutId": "p1", "predefinedLayout": "BLANK"}})
    assert not created({"slideLayoutReference": {"predefinedLayout": "TWO_COLUMNS"}})


def _forbidden(reason: str | None, message: str) -> dict:
    error = {"code": 403, "message": message, "status": "PERMISSION_DENIED"}
    if reason:
        error["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason,
                             "domain": "googleapis.com"}]
    return {"error": error}


@pytest.mark.parametrize("reason, message, code, says", [
    ("SERVICE_DISABLED", "Google Slides API has not been used in project 123 before or it is disabled.",
     "api_not_enabled", "not enabled in the Google Cloud project"),
    ("ACCESS_TOKEN_SCOPE_INSUFFICIENT", "Request had insufficient authentication scopes.",
     "scope_missing", "connect again at level full"),
    (None, "The caller does not have permission", "permission_missing", "must share it"),
])
def test_a_403_is_named_by_the_reason_google_gives(slides, reason, message, code, says):
    with pytest.raises(engine.Refused) as raised:
        _call(slides, "get_presentation", {"presentation_id": DECK}, answer(403, _forbidden(reason, message)))
    refused = raised.value
    assert refused.code == code and refused.retryable is False
    assert says in str(refused) and "the reason in the response" not in str(refused)
