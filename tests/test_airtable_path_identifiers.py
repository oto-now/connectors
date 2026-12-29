"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.airtable.client import AirtableClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b", "%2e%2e", True])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_record("app1", "Table", v),
    lambda c, v: c.delete_record("app1", v, "rec1"),
    lambda c, v: c.delete_record(v, "Table", "rec1"),
    lambda c, v: c.update_comment("app1", "Table", "rec1", v, "text"),
    lambda c, v: c.delete_comment("app1", "Table", "rec1", v),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    monkeypatch.setattr(requests, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(AirtableClient("k"), value)
