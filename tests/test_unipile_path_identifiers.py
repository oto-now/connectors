"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.unipile import UnipileClient

ACCOUNT = "/acc"


@pytest.fixture
def client():
    return UnipileClient(api_key="k", account_id="acc")


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b", "%2e%2e"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_account(value),
    lambda client, value: client.patch_chat(value, "setPinnedStatus", True),
    lambda client, value: client.cancel_invitation(value),
    lambda client, value: client.react_message(value, "LIKE", chat_id="c1"),
    lambda client, value: client.comment_post("p1", "Hello", comment_id=value),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, client, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(client, value)


def test_an_account_id_holds_no_slash(monkeypatch, client):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        client.delete_account("a/b")


@pytest.mark.parametrize("call,path", [
    (lambda client: client.react_message("m2==", "LIKE", chat_id="c/1=="), "/chats/c%2F1%3D%3D/messages/m2%3D%3D/reactions"),
    (lambda client: client.comment_post("p1", "Hello", comment_id="c%1"), "/posts/p1/comments/c%251"),
    (lambda client: client.comment_post("p1", "Hello"), "/posts/p1/comments"),
    (lambda client: client.endorse_profile("n%c3%a9e-1", 7), "/linkedin/member/n%25c3%25a9e-1/endorse-skill"),
    (lambda client: client.cancel_invitation("i%1"), "/users/me/relation-requests/i%251/cancel"),
])
def test_an_opaque_identifier_stays_one_segment(monkeypatch, client, call, path):
    sent = []
    monkeypatch.setattr(client, "_request", lambda method, url, **k: sent.append(url) or {})
    call(client)
    assert sent[-1].endswith(ACCOUNT + path)
