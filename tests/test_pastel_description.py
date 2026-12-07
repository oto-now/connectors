"""La description pastel, jouée par le moteur (`oto.connectors.engine`) contre un faux tiers, sans réseau.

Pastel n'a pas de client Python : la description est la seule source des requêtes. Ici, ce qu'elle envoie (le jeton
en `Authorization: Bearer`, jamais en query ; le corps d'un commentaire épinglé, nom de l'auteur compris ; une
modification réduite aux champs qui changent), ce qu'elle retire des réponses (courriels, facturation, propriétaire
d'un canvas, adresses d'avatar et de capture, données du navigateur), le refus du jeton sous un 400, les côtés lire
et agir, et la confirmation de ce qui publie ou détruit.
"""
from __future__ import annotations

import jsonschema
import pytest

from engine_fake import answer, play, sent
from oto.connectors import descriptions, engine
from oto.connectors.engine import transport

BASE = "https://api.usepastel.com/v1"
TOKEN = "test-token-not-real-0123456789"


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


@pytest.fixture(scope="module")
def pastel() -> dict:
    return descriptions.load("pastel")


def _one(description: dict, function: str, arguments: dict, body=None):
    result, vendor = play(description, function, arguments, answer(200, body if body is not None else {}),
                          credential={"api_key": TOKEN})
    (request,) = vendor.requests
    return result, sent(request, BASE)


def _comment(**extra) -> dict:
    return {"id": 2000001, "number": 1, "comment": "Shorten this sentence.", "status": "active", "path": "/",
            "targetSelector": "h1", "fallbackTargetSelector": "body h1", "targetOffsetX": 50, "targetOffsetY": 50,
            "userName": "Someone", "avatarUrl": "https://avatars.example.test/a.png",
            "screenshotUrl": "https://assets.example.test/s.jpg", "afterScreenshotUrl": None,
            "metadata": {"ua": "Made-up browser"}, **extra}


def _canvas_embedded() -> dict:
    return {"id": 1000001, "title": "Site", "User": {"id": 3000001, "email": "owner@example.test"},
            "Customer": {"id": 0, "planId": "made-up"}}


def test_classes_and_sides(pastel):
    by_name = {f["name"]: f for f in pastel["functions"]}
    assert {name: f["class"] for name, f in by_name.items()} == {
        "get_me": "read", "list_canvases": "read", "get_canvas": "read", "list_comments": "read",
        "create_comment": "sensitive", "reply_to_comment": "sensitive", "set_comment_status": "write",
        "edit_comment": "sensitive",
        "delete_comment": "sensitive", "list_canvas_users": "read", "assign_comment": "sensitive",
        "list_labels": "read"}
    assert {name for name, f in by_name.items() if f["class"] == "sensitive" and f["effect"] == "send"} == {
        "create_comment", "reply_to_comment", "edit_comment", "assign_comment"}
    assert by_name["delete_comment"]["effect"] == "destroy"
    assert all("confirm" in f for f in by_name.values() if f["class"] == "sensitive")


def test_the_token_goes_as_a_bearer_and_never_in_the_query(pastel):
    _, parts = _one(pastel, "list_canvases", {"limit": 20, "offset": 20}, [])
    assert (parts["method"], parts["path"], parts["query"]) == ("GET", "/users/me/canvases",
                                                                [["limit", "20"], ["offset", "20"]])
    assert parts["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in repr(parts["query"])


def test_the_user_keeps_only_its_projection(pastel):
    assert pastel["connector"]["probe"] == {"function": "get_me", "non_empty": ["id"]}
    result, parts = _one(pastel, "get_me", {}, {
        "id": 3000001, "username": "someone", "name": "Someone", "email": "someone@example.test", "role": "admin",
        "isGuest": None, "TeamId": 4000001, "Customer": {"billingEmail": "billing@example.test"},
        "myEmailSettings": {"frequency": "daily"}})
    assert (parts["method"], parts["path"]) == ("GET", "/sessions/me")
    assert result == {"id": 3000001, "username": "someone", "name": "Someone", "role": "admin", "isGuest": None,
                      "TeamId": 4000001}


def test_a_canvas_loses_its_owner_and_billing_customer(pastel):
    canvas = {**_canvas_embedded(), "subdomain": "ab12cd34", "thumbnailUrl": "https://assets.example.test/t.jpg",
              "CanvasRevisions": [{"id": 1000002, "number": 1, "CanvasId": 1000001}],
              "CanvasUsers": [{"UserId": 3000001}], "exportSettings": None}
    result, parts = _one(pastel, "get_canvas", {"link_id": "ab12cd34"}, canvas)
    assert (parts["method"], parts["path"]) == ("GET", "/canvases/ab12cd34/subdomain")
    served = repr(result)
    assert "example.test" not in served and "Customer" not in served and "CanvasUsers" not in served
    assert result["CanvasRevisions"][0]["id"] == 1000002
    result, _ = _one(pastel, "list_canvases", {"limit": 20}, [canvas])
    assert "example.test" not in repr(result) and "ab12cd34" in repr(result)


def test_listed_comments_lose_avatars_screenshots_and_browser_data(pastel):
    reply = {"id": 2100001, "comment": "Done.", "userName": "Someone", "avatarUrl": "https://avatars.example.test/b.png",
             "AccessToken": None}
    result, parts = _one(pastel, "list_comments", {"canvas_id": 1000001},
                         [_comment(AnnotationReplies=[reply], AccessToken={"id": 5, "name": "guest-link"})])
    assert (parts["method"], parts["path"]) == ("GET", "/canvases/1000001/annotations")
    served = repr(result)
    assert "example.test" not in served and "Made-up browser" not in served and "AccessToken" not in served
    assert "guest-link" not in served
    assert "Shorten this sentence." in served and "Done." in served and "body h1" in served


def test_create_comment_pins_it_with_its_author_and_nothing_more(pastel):
    result, parts = _one(pastel, "create_comment", {
        "canvas_id": 1000001, "revision_id": 1000002, "path": "/", "selector": "h1", "fallback_selector": "body h1",
        "offset_x": 50, "offset_y": 50, "comment": "Shorten this sentence.", "author_name": "Someone"}, _comment())
    assert (parts["method"], parts["path"]) == ("POST", "/annotations")
    assert parts["body"] == {
        "CanvasId": 1000001, "CanvasRevisionId": 1000002, "path": "/", "targetSelector": "h1",
        "fallbackTargetSelector": "body h1", "targetOffsetX": 50, "targetOffsetY": 50,
        "comment": "Shorten this sentence.", "userName": "Someone"}
    assert "example.test" not in repr(result)


def test_the_author_name_is_required_and_personal(pastel):
    (create,) = [f for f in pastel["functions"] if f["name"] == "create_comment"]
    assert "author_name" in create["input"]["required"]
    assert create["input"]["properties"]["author_name"]["personal"] is True


def test_a_comment_text_is_personal_wherever_it_is_given(pastel):
    for function in pastel["functions"]:
        comment = function["input"]["properties"].get("comment")
        if comment is not None:
            assert comment["personal"] is True, function["name"]


def test_the_canvases_page_size_is_required(pastel):
    (canvases,) = [f for f in pastel["functions"] if f["name"] == "list_canvases"]
    assert not jsonschema.Draft202012Validator(canvases["input"]).is_valid({"offset": 20})


def test_a_status_change_sends_the_status_alone(pastel):
    result, parts = _one(pastel, "set_comment_status", {"comment_id": 2000001, "status": "resolved"},
                         _comment(status="resolved", Canvas=_canvas_embedded()))
    assert (parts["method"], parts["path"], parts["body"]) == ("PUT", "/annotations/2000001", {"status": "resolved"})
    assert "Canvas" not in result and "example.test" not in repr(result)
    (status,) = [f for f in pastel["functions"] if f["name"] == "set_comment_status"]
    assert not jsonschema.Draft202012Validator(status["input"]).is_valid({"comment_id": 2000001, "status": "done"})


def test_an_edit_publishes_so_it_is_confirmed_and_sends_only_what_changes(pastel):
    (edit,) = [f for f in pastel["functions"] if f["name"] == "edit_comment"]
    assert (edit["class"], edit["effect"]) == ("sensitive", "send") and "summary" in edit["confirm"]
    assert "status" not in edit["input"]["properties"]
    _, parts = _one(pastel, "edit_comment", {"comment_id": 2000001, "private": False}, _comment())
    assert (parts["method"], parts["path"], parts["body"]) == ("PUT", "/annotations/2000001", {"isPrivate": False})
    assert not jsonschema.Draft202012Validator(edit["input"]).is_valid({"comment_id": 2000001})


def test_reply_delete_and_assign_calls(pastel):
    result, parts = _one(pastel, "reply_to_comment", {"comment_id": 2000001, "comment": "Done."}, {
        "id": 2100001, "comment": "Done.", "avatarUrl": "https://avatars.example.test/b.png", "AccessToken": None})
    assert (parts["method"], parts["path"], parts["body"]) == ("POST", "/annotations/2000001/replies",
                                                               {"comment": "Done."})
    assert "example.test" not in repr(result) and "AccessToken" not in result
    result, parts = _one(pastel, "delete_comment", {"comment_id": 2000001}, _comment(Canvas=_canvas_embedded()))
    assert (parts["method"], parts["path"]) == ("DELETE", "/annotations/2000001")
    assert "example.test" not in repr(result)
    _, parts = _one(pastel, "assign_comment", {"comment_id": 2000001, "user_id": 3000001}, _comment())
    assert (parts["method"], parts["path"]) == ("POST", "/annotations/2000001/assigned-user/3000001")


def test_canvas_users_lose_their_mail_and_settings(pastel):
    result, parts = _one(pastel, "list_canvas_users", {"canvas_id": 1000001}, [{
        "id": 3000001, "username": "someone", "name": "Someone", "email": "someone@example.test",
        "avatarUrl": "https://avatars.example.test/a.png", "hasPassword": True,
        "myEmailSettings": {"frequency": "daily"}, "clientEmailSettings": {"frequency": "daily"}, "TeamId": 4000001}])
    assert (parts["method"], parts["path"]) == ("GET", "/canvases/1000001/users")
    served = repr(result)
    assert "example.test" not in served and "EmailSettings" not in served and "hasPassword" not in served
    assert "Someone" in served


def test_a_refused_token_marks_the_account_under_its_400(pastel):
    with pytest.raises(engine.Refused) as raised:
        play(pastel, "get_me", {}, answer(400, {"error": "InvalidParameter", "message": "Invalid API token provided.",
                                                "meta": {"parameter": "token"}}), credential={"api_key": TOKEN})
    assert raised.value.code == "access_rejected"
    assert raised.value.marks_account == "credential_rejected"
    with pytest.raises(engine.Refused) as raised:
        play(pastel, "create_comment", {
            "canvas_id": 1, "revision_id": 1, "path": "/", "selector": "h1", "fallback_selector": "h1", "offset_x": 0,
            "offset_y": 0, "comment": "x", "author_name": "y"},
            answer(400, {"error": "InvalidParameter", "message": "Please enter a name.", "meta": {"parameter": "userName"}}),
            credential={"api_key": TOKEN})
    assert raised.value.code == "invalid_request"
    assert raised.value.marks_account is None
