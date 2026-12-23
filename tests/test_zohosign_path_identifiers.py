"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.zohosign.client import ZohoSignClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.remind(value),
    lambda client, value: client.recall(value),
    lambda client, value: client.create_from_template(value, [{"action_id": "1"}]),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(ZohoSignClient("id", "secret", "refresh", api_domain="https://sign.example", accounts_url="https://accounts.example"), value)
