"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.grain.client import GrainClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b", "%2e%2e", True])
@pytest.mark.parametrize("call", [
    lambda c, v: c.update_recording(v, "title"),
    lambda c, v: c.remove_tag("r1", v),
    lambda c, v: c.remove_tag(v, "tag"),
    lambda c, v: c.delete_hook(v),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    monkeypatch.setattr(requests, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(GrainClient("k"), value)
