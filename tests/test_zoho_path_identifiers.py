"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.zoho.client import ZohoClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_record("Leads", value),
    lambda client, value: client.delete_record(value, "1"),
    lambda client, value: client.create_record(value, {"Last_Name": "x"}),
    lambda client, value: client.update_record(value, "1", {"Last_Name": "x"}),
    lambda client, value: client.create_note("Leads", value, "title", "text"),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(ZohoClient("id", "secret", "refresh"), value)


@pytest.mark.parametrize("word", ["settings", "coql", "users", "org", "files", "Users", "ORG"])
def test_a_reserved_word_is_no_module(monkeypatch, word):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(ValueError, match="reserved"):
        ZohoClient("id", "secret", "refresh").create_record(word, {"Last_Name": "x"})


def test_the_users_are_read(monkeypatch):
    sent = []
    client = ZohoClient("id", "secret", "refresh")
    monkeypatch.setattr(client, "_request", lambda method, path, **k: sent.append((method, path)) or {})
    client.list_records("users", fields="id,email")
    client.get_record("users", "12")
    assert sent == [("GET", "users"), ("GET", "users/12")]


@pytest.mark.parametrize("module", ["1Leads", "Lead s", "Leads?x=1", "Leads-2"])
def test_a_module_has_the_form_of_an_api_name(monkeypatch, module):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        ZohoClient("id", "secret", "refresh").delete_record(module, "1")
