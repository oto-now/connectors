"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.hubspot.client import HubSpotClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b", "%2e%2e", True])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_object("contacts", v),
    lambda c, v: c.delete_object(v, "1"),
    lambda c, v: c.update_object("contacts", v, {"a": "b"}),
    lambda c, v: c.delete_property("contacts", v),
    lambda c, v: c.delete_list(v),
    lambda c, v: c.get_sequence(v),
    lambda c, v: c.get_sequence(v, user_id="1"),
    lambda c, v: c.get_contact_enrollment(v),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    monkeypatch.setattr(requests, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(HubSpotClient("k"), value)
