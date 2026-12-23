"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.claap.client import ClaapClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_recording(value),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(ValueError):
        call(ClaapClient(api_key="k"), value)
