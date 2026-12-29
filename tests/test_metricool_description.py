"""La description metricool, jouée par le moteur (`oto.connectors.engine`) contre un faux tiers, sans réseau.

Metricool n'a pas de client Python : la description est la seule source des requêtes. Ici, ce qu'elle envoie (le
jeton dans `X-Mc-Auth`, jamais en query ; `userId`, le réglage du compte, et `blogId` en query à chaque appel ; le corps d'une publication
planifiée ; le seul champ `publicationDate` d'une reprogrammation), ce qu'elle retire des réponses (le courriel de
l'auteur d'une publication), les côtés lire et agir, et la confirmation de ce qui publie ou détruit.
"""
from __future__ import annotations

import jsonschema
import pytest

from engine_fake import answer, play, sent
from oto.connectors import descriptions, engine
from oto.connectors.engine import transport

BASE = "https://app.metricool.com/api"
TOKEN = "test-token-not-real-0123456789"
IDS = {"blog_id": 7654321}
SETTINGS = {"user_id": "1234567"}
IDS_QUERY = [["userId", "1234567"], ["blogId", "7654321"]]


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


@pytest.fixture(scope="module")
def metricool() -> dict:
    return descriptions.load("metricool")


def _one(description: dict, function: str, arguments: dict, body=None):
    result, vendor = play(description, function, arguments, answer(200, body if body is not None else {"data": []}),
                          credential={"user_token": TOKEN}, settings=SETTINGS)
    (request,) = vendor.requests
    return result, sent(request, BASE)


def _post(**extra) -> dict:
    return {"id": 98765, "publicationDate": {"dateTime": "2026-12-10T09:30:00", "timezone": "Europe/Paris"},
            "text": "Hello", "providers": [{"network": "linkedin", "status": "PENDING"}], **extra}


def test_classes_and_sides(metricool):
    by_name = {f["name"]: f for f in metricool["functions"]}
    assert {name: f["class"] for name, f in by_name.items()} == {
        "get_account": "read", "list_brands": "read", "list_scheduled_posts": "read", "get_scheduled_post": "read",
        "prepare_media": "write", "create_scheduled_post": "sensitive", "reschedule_post": "sensitive",
        "delete_scheduled_post": "sensitive", "get_best_times": "read", "get_metric_timeline": "read",
        "get_metric_total": "read", "list_instagram_posts": "read", "list_linkedin_posts": "read"}
    assert by_name["prepare_media"]["act"] is False
    assert by_name["create_scheduled_post"]["effect"] == "send"
    assert by_name["delete_scheduled_post"]["effect"] == "destroy"
    assert by_name["reschedule_post"]["effect"] == "send"
    assert all("confirm" in f for f in by_name.values() if f["class"] == "sensitive")


def test_the_token_goes_in_its_header_and_never_in_the_query(metricool):
    _, parts = _one(metricool, "list_brands", {})
    assert (parts["method"], parts["path"], parts["query"]) == ("GET", "/v2/settings/brands", [["userId", "1234567"]])
    assert parts["headers"]["x-mc-auth"] == TOKEN
    assert TOKEN not in repr(parts["query"])


def test_the_account_comes_from_the_token_alone_and_never_returns_its_tokens(metricool):
    assert metricool["connector"]["probe"] == {"function": "get_account", "non_empty": ["userId"]}
    result, parts = _one(metricool, "get_account", {}, {
        "userId": 1234567, "username": "someone@example.test", "token": "account-token-0", "refreshToken": "refresh-0",
        "isFree": False, "state": "OK"})
    assert (parts["method"], parts["path"], parts["query"]) == ("GET", "/admin/userstatus", [])
    assert result == {"userId": 1234567, "isFree": False, "state": "OK"}


def test_every_function_but_get_account_sends_the_user_id_of_the_account(metricool):
    """`userId` vient du réglage du compte, jamais d'un argument ; `blogId` reste un argument requis."""
    for function in metricool["functions"]:
        assert "user_id" not in function["input"]["properties"], function["name"]
        if function["name"] == "get_account":
            assert "query_settings" not in function["call"]
            continue
        assert function["call"]["query_settings"] == {"userId": "user_id"}, function["name"]
        if function["name"] != "list_brands":
            assert function["input"]["required"][0] == "blog_id", function["name"]
            assert function["call"]["query"]["blogId"] == "blog_id", function["name"]


def test_an_account_without_its_user_id_sends_nothing(metricool):
    """Un compte connecté avant la 2.0.0 n'a pas le réglage : refusé avant tout envoi ; son libellé dit où le lire."""
    with pytest.raises(engine.AccountSettingError, match="user_id"):
        play(metricool, "list_brands", {}, credential={"user_token": TOKEN})
    (setting,) = metricool["connector"]["settings"]
    assert "userId=" in setting["label"] and len(setting["label"]) <= 80


def test_create_scheduled_post_builds_the_scheduled_post_body(metricool):
    result, parts = _one(metricool, "create_scheduled_post", {
        **IDS, "publication_date": "2026-12-10T09:30:00", "timezone": "Europe/Paris", "text": "Hello",
        "providers": [{"network": "linkedin"}, {"network": "instagram"}],
        "media": ["https://static.example.test/v.jpg"], "instagram_data": {"type": "POST"}, "auto_publish": True,
    }, {"data": _post(creatorUserMail="someone@example.test", creatorAgencyUserMail="agency@example.test")})
    assert (parts["method"], parts["path"], parts["query"]) == ("POST", "/v2/scheduler/posts", IDS_QUERY)
    assert parts["body"] == {
        "publicationDate": {"dateTime": "2026-12-10T09:30:00", "timezone": "Europe/Paris"}, "text": "Hello",
        "providers": [{"network": "linkedin"}, {"network": "instagram"}], "media": ["https://static.example.test/v.jpg"],
        "autoPublish": True, "instagramData": {"type": "POST"}}
    assert "example.test" not in repr({k: v for k, v in result["data"].items() if k.startswith("creator")})
    assert "creatorUserMail" not in result["data"] and "creatorAgencyUserMail" not in result["data"]


def test_listed_posts_lose_their_creator_mail(metricool):
    result, parts = _one(metricool, "list_scheduled_posts", {
        **IDS, "start": "2026-12-01T00:00:00", "end": "2026-12-31T23:59:59", "timezone": "Europe/Paris"},
        {"data": [_post(creatorUserMail="someone@example.test")]})
    assert parts["query"] == IDS_QUERY + [["start", "2026-12-01T00:00:00"], ["end", "2026-12-31T23:59:59"],
                                          ["timezone", "Europe/Paris"]]
    assert "someone@example.test" not in repr(result)


def test_reschedule_sends_only_the_date(metricool):
    _, parts = _one(metricool, "reschedule_post", {
        **IDS, "post_id": 98765, "publication_date": "2026-12-11T09:30:00", "timezone": "Europe/Paris"},
        {"data": True})
    assert (parts["method"], parts["path"]) == ("PATCH", "/v2/scheduler/posts/98765")
    assert sorted(parts["query"]) == sorted(IDS_QUERY + [["fields", "publicationDate"]])
    assert parts["body"] == {"publicationDate": {"dateTime": "2026-12-11T09:30:00", "timezone": "Europe/Paris"}}


def test_prepare_media_asks_for_detailed_errors(metricool):
    _, parts = _one(metricool, "prepare_media", {**IDS, "url": "https://example.test/v.jpg"}, {"data": "x"})
    assert (parts["method"], parts["path"]) == ("GET", "/actions/normalize/image/url")
    assert sorted(parts["query"]) == sorted(IDS_QUERY + [["url", "https://example.test/v.jpg"],
                                                         ["detailedErrors", "true"]])


def test_the_served_schema_refuses_a_time_with_an_offset(metricool):
    """Metricool lit une heure locale et son fuseau à part : l'hôte, qui valide l'entrée, refuse un décalage."""
    (function,) = [f for f in metricool["functions"] if f["name"] == "get_metric_total"]
    validator = jsonschema.Draft202012Validator(function["input"])
    base = {**IDS, "network": "instagram", "metric": "reach", "to": "2026-11-30T23:59:59"}
    assert validator.is_valid({**base, "from": "2026-11-01T00:00:00"})
    assert not validator.is_valid({**base, "from": "2026-11-01T00:00:00+01:00"})
    assert not validator.is_valid({**base, "from": "2026-11-01"})


def test_a_rejected_token_marks_the_account(metricool):
    with pytest.raises(engine.Refused) as raised:
        play(metricool, "list_brands", {}, answer(401, {"error": "unauthorized"}),
             credential={"user_token": TOKEN}, settings=SETTINGS)
    assert raised.value.code == "access_rejected"
    assert raised.value.marks_account == "credential_rejected"


def test_a_post_loses_creators_reviewers_and_notes_in_its_thread_too(metricool):
    post = _post(creatorUserMail="someone@example.test", creatorAgencyUserMail="agency@example.test",
                 descendants=[{"id": 98766, "text": "Next", "creatorUserMail": "someone@example.test",
                               "creatorAgencyUserMail": "agency@example.test"}],
                 postApprovalData={"approvalStatus": "PENDING", "approvalEvents": [{"mail": "reviewer@example.test"}]},
                 notes=[{"id": 1, "userName": "Someone", "profilePicture": "https://cdn.example.test/p.jpg"}])
    for function, body in (("get_scheduled_post", {"data": post}), ("list_scheduled_posts", {"data": [post]})):
        arguments = {**IDS, "post_id": 98765} if function == "get_scheduled_post" else {
            **IDS, "start": "2026-12-01T00:00:00", "end": "2026-12-31T23:59:59"}
        result, _ = _one(metricool, function, arguments, body)
        served = repr(result)
        assert "example.test" not in served and "Someone" not in served, function
        assert "postApprovalData" not in served and "notes" not in served, function
        assert "Next" in served and "Hello" in served, function


def test_published_posts_lose_their_photo_address(metricool):
    result, _ = _one(metricool, "list_instagram_posts", {**IDS, "from": "2026-11-01T00:00:00", "to": "2026-11-30T23:59:59"},
                     {"data": [{"postId": "1", "likes": 3, "imageUrl": "https://cdn.example.test/i.jpg"}]})
    assert "cdn.example.test" not in repr(result) and "likes" in repr(result)
    result, _ = _one(metricool, "list_linkedin_posts", {**IDS, "from": "2026-11-01T00:00:00", "to": "2026-11-30T23:59:59"},
                     {"data": [{"postId": "1", "clicks": 3, "picture": "https://cdn.example.test/p.jpg"}]})
    assert "cdn.example.test" not in repr(result) and "clicks" in repr(result)


def test_network_options_are_closed_and_carry_no_paid_boost(metricool):
    (create,) = [f for f in metricool["functions"] if f["name"] == "create_scheduled_post"]
    properties = create["input"]["properties"]
    assert properties["providers"]["items"]["additionalProperties"] is False
    for name, schema in properties.items():
        if name.endswith("_data"):
            assert schema["additionalProperties"] is False, name
            assert not any(key.lower().startswith("boost") for key in schema["properties"]), name
