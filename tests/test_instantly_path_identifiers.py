"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.instantly.client import InstantlyClient


@pytest.fixture(autouse=True)
def _no_request(monkeypatch):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_webhook(value),
    lambda client, value: client.update_campaign(value, name="n"),
    lambda client, value: client.mark_thread_as_read(value),
])
def test_an_invalid_identifier_is_refused_before_a_request(call, value):
    with pytest.raises(ValueError):
        call(InstantlyClient(api_key="k"), value)
