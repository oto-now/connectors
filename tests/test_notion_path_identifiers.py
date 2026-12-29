"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.notion.lib.notion_client import NotionClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_block(value),
    lambda client, value: client.delete_view(value),
    lambda client, value: client.update_page(value, in_trash=True),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(ValueError):
        call(NotionClient(token="k", cache_enabled=False), value)
