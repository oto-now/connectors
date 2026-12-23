"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.attio.client import AttioClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b", "%2e%2e", True])
@pytest.mark.parametrize("call", [
    lambda c, v: c.people.delete(v),
    lambda c, v: c.people.update(v, name="x"),
    lambda c, v: c.notes.delete(v),
    lambda c, v: c.tasks.delete(v),
    lambda c, v: c.lists.update(v, name="x"),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    monkeypatch.setattr(requests, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(AttioClient("k"), value)
