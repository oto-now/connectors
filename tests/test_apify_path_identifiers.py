"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.apify.client import ApifyClient
from oto.tools.common.path_segment import PathSegmentRefused


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.abort_run(value),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(ApifyClient(api_key="k"), value)


@pytest.mark.parametrize("value", ["..", ".", "", None])
def test_an_invalid_actor_is_refused_before_a_request(monkeypatch, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        ApifyClient(api_key="k").run(value)
