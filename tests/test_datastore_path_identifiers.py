"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.datastore.client import DatastoreClient


@pytest.fixture(autouse=True)
def _no_request(monkeypatch):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_namespace(value),
    lambda client, value: client.delete_row("12", value),
    lambda client, value: client.update(value, "r1", {}),
])
def test_an_invalid_identifier_is_refused_before_a_request(call, value):
    with pytest.raises(PathSegmentRefused):
        call(DatastoreClient(base_url="https://example.test", token="t"), value)


def test_a_table_name_stays_one_segment(monkeypatch):
    sent = []
    client = DatastoreClient(base_url="https://example.test", token="t")
    monkeypatch.setattr(client, "_req", lambda method, path, **k: sent.append(path) or {"url": ""})
    client.url("Margin 50%")
    client.url("a\\b")
    assert sent == ["/api/datastore/namespaces/Margin%2050%25/url", "/api/datastore/namespaces/a%5Cb/url"]


@pytest.mark.parametrize("value", ["x/rows/5", "x%2frows%2f5", "x%2Frows%2F5", "x%252frows%252f5", "Margin / Q3"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_namespace(value),
    lambda client, value: client.delete_row(value, "r1"),
    lambda client, value: client.update(value, "r1", {}),
    lambda client, value: client.url(value),
])
def test_a_slash_is_refused_the_server_would_read_another_route(call, value):
    with pytest.raises(PathSegmentRefused, match="addressed by its number"):
        call(DatastoreClient(base_url="https://example.test", token="t"), value)
