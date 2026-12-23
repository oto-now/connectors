"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.pipecorn.client import PipecornClient


@pytest.fixture(autouse=True)
def _no_request(monkeypatch):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_search(value),
    lambda client, value: client.delete_persona(value),
    lambda client, value: client.update_list(value, companies=[{"name": "Example"}]),
])
def test_an_invalid_identifier_is_refused_before_a_request(call, value):
    with pytest.raises(ValueError):
        call(PipecornClient(api_key="k"), value)
