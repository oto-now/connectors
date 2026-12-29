"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.dropcontact.client import DropcontactClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b", "%2e%2e", True])
@pytest.mark.parametrize("call", [
    lambda c, v: c.fetch(v),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    monkeypatch.setattr(requests, "get", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(DropcontactClient("k"), value)
