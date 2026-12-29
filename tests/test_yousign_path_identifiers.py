"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.yousign.client import YousignClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b", "%2e%2e", True])
@pytest.mark.parametrize("call", [
    lambda c, v: c.cancel_signature_request(v),
    lambda c, v: c.delete_signature_request(v),
    lambda c, v: c.update_field("s", "d", v, x=1),
    lambda c, v: c.delete_field("s", "d", v),
    lambda c, v: c.delete_field("s", v, "f"),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    monkeypatch.setattr(requests, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(YousignClient("k"), value)
