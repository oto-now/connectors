"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.audio.client import AudioClient
from oto.tools.common.path_segment import PathSegmentRefused


@pytest.fixture(autouse=True)
def _no_request(monkeypatch):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete(value),
    lambda client, value: client.summarize(value),
])
def test_an_invalid_identifier_is_refused_before_a_request(call, value):
    with pytest.raises(PathSegmentRefused):
        call(AudioClient(api_token="t"), value)
