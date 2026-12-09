"""Les commentaires d'un fichier dans la description google_drive : `list_comments` et `reply_comment`.

Jouées par le moteur (`oto.connectors.engine`) contre un faux tiers, sans réseau, sur une requête et une réponse
enregistrées : Drive exige `fields` sur chaque appel aux commentaires, qui part en constante ; la liste rend les
réponses et l'ancrage (`quotedFileContent`) de chaque commentaire, page par page ; la réponse à un commentaire part en
corps JSON, `action: resolve` seulement quand l'agent le donne, et se confirme : son auteur est notifié.
"""
from __future__ import annotations

import jsonschema
import pytest

from engine_fake import Vendor, answer, sent, session
from oto.connectors import descriptions, engine
from oto.connectors.engine import transport

BASE = "https://www.googleapis.com"
TOKEN = "ya29.test-token-not-real"
FILE = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"
COMMENT = "AAAAexampleCommentId01"


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


@pytest.fixture(scope="module")
def drive() -> dict:
    return descriptions.load("google_drive")


def _fn(description: dict, name: str) -> dict:
    return next(f for f in description["functions"] if f["name"] == name)


def _call(description: dict, function: str, arguments: dict, *answers, access_level: str | None = None):
    vendor = Vendor(*(answers or (answer(200, {}),)))
    result = engine.call(description, function, arguments, credential={}, token=TOKEN, session=session(vendor),
                         access_level=access_level)
    return result, vendor


def _comment(**extra) -> dict:
    return {"id": COMMENT, "content": "Which date?", "createdTime": "2026-12-03T10:00:00.000Z",
            "modifiedTime": "2026-12-03T10:00:00.000Z", "resolved": False, "author": {"displayName": "Jane Doe", "me": False},
            "quotedFileContent": {"mimeType": "text/html", "value": "the signing date"}, "anchor": "kix.example0001",
            "replies": [{"id": "AAAAexampleReplyId01", "content": "The 4th.", "createdTime": "2026-12-03T11:00:00.000Z",
                         "author": {"displayName": "John Roe", "me": True}}], **extra}


def test_version_classes_and_scopes(drive):
    assert drive["connector"]["version"] == "1.4.3"
    listing, reply = _fn(drive, "list_comments"), _fn(drive, "reply_comment")
    assert (listing["class"], listing["scopes"]) == ("read", ["https://www.googleapis.com/auth/drive.readonly"])
    assert (reply["class"], reply["effect"]) == ("sensitive", "send")
    assert reply["scopes"] == ["https://www.googleapis.com/auth/drive"]
    assert "{comment_id}" in reply["confirm"]["summary"] and "{file_id}" in reply["confirm"]["summary"]


def test_list_comments_asks_for_replies_and_anchor_and_pages(drive):
    first = {"comments": [_comment()], "nextPageToken": "page-2"}
    second = {"comments": [_comment(id="AAAAexampleCommentId02", resolved=True, replies=[])]}
    result, vendor = _call(drive, "list_comments", {"file_id": FILE, "include_deleted": True, "page_size": 100,
                                                    "all_pages": True},
                           answer(200, first), answer(200, second))
    one, two = (sent(request, BASE) for request in vendor.requests)
    assert (one["method"], one["path"]) == ("GET", f"/drive/v3/files/{FILE}/comments")
    query = dict(one["query"])
    assert query["includeDeleted"] in ("true", "True") and query["pageSize"] == "100"
    assert query["fields"] == ("nextPageToken,comments(id,content,createdTime,modifiedTime,resolved,deleted,"
                               "author(displayName,me),quotedFileContent(mimeType,value),anchor,replies(id,content,"
                               "action,createdTime,modifiedTime,deleted,author(displayName,me)))")
    assert "supportsAllDrives" not in query
    assert dict(two["query"])["pageToken"] == "page-2"
    assert [c["id"] for c in result["items"]] == [COMMENT, "AAAAexampleCommentId02"]
    assert result["items"][0]["quotedFileContent"]["value"] == "the signing date"
    assert result["items"][0]["replies"][0]["content"] == "The 4th."


def test_list_comments_projects_each_comment(drive):
    """A key Drive would add to a comment beyond `fields` stays out of what the agent reads."""
    listing = _fn(drive, "list_comments")
    assert listing["output"]["projection"] == ["id", "content", "createdTime", "modifiedTime", "resolved", "deleted",
                                               "author", "quotedFileContent", "anchor", "replies"]
    result, _ = _call(drive, "list_comments", {"file_id": FILE},
                      answer(200, {"comments": [_comment(kind="drive#comment", htmlContent="<b>Which date?</b>")]}))
    item = result["items"][0]
    assert "kind" not in item and "htmlContent" not in item
    assert item["replies"][0]["content"] == "The 4th."


def test_list_comments_is_served_at_level_read_and_reply_is_not(drive):
    _, vendor = _call(drive, "list_comments", {"file_id": FILE}, answer(200, {"comments": []}), access_level="read")
    assert len(vendor.requests) == 1
    with pytest.raises(engine.Refused) as raised:
        _call(drive, "reply_comment", {"file_id": FILE, "comment_id": COMMENT, "content": "Done."}, access_level="read")
    assert raised.value.code == "access_level_denied"


def test_reply_comment_sends_the_reply_and_resolves_only_when_asked(drive):
    reply = {"id": "AAAAexampleReplyId02", "content": "Done.", "action": "resolve",
             "createdTime": "2026-12-04T09:00:00.000Z", "author": {"displayName": "John Roe", "me": True}}
    result, vendor = _call(drive, "reply_comment", {"file_id": FILE, "comment_id": COMMENT, "content": "Done.",
                                                     "action": "resolve"}, answer(200, reply))
    parts = sent(vendor.requests[0], BASE)
    assert (parts["method"], parts["path"]) == ("POST", f"/drive/v3/files/{FILE}/comments/{COMMENT}/replies")
    assert parts["query"] == [["fields", "id,content,action,createdTime,author(displayName,me)"]]
    assert parts["body"] == {"content": "Done.", "action": "resolve"}
    assert result == reply
    _, vendor = _call(drive, "reply_comment", {"file_id": FILE, "comment_id": COMMENT, "content": "Noted."},
                      answer(200, {"id": "AAAAexampleReplyId03", "content": "Noted."}))
    assert sent(vendor.requests[0], BASE)["body"] == {"content": "Noted."}


def test_an_unknown_comment_is_named(drive):
    with pytest.raises(engine.Refused) as raised:
        _call(drive, "reply_comment", {"file_id": FILE, "comment_id": COMMENT, "content": "Done."},
              answer(404, {"error": {"code": 404, "message": "Comment not found: AAAAexampleCommentId01."}}))
    assert raised.value.code == "comment_not_found"


def test_the_served_schema_admits_resolve_only(drive):
    validator = jsonschema.Draft202012Validator(_fn(drive, "reply_comment")["input"])
    base = {"file_id": FILE, "comment_id": COMMENT, "content": "Done."}
    assert validator.is_valid(base) and validator.is_valid({**base, "action": "resolve"})
    assert not validator.is_valid({**base, "action": "reopen"})
    assert not validator.is_valid({"file_id": FILE, "comment_id": COMMENT})
