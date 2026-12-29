"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.minari.client import MinariClient


@pytest.fixture(autouse=True)
def _no_request(monkeypatch):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))


@pytest.mark.parametrize("value", ["..", ".", "", "a/../b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_list(value),
    lambda client, value: client.remove_contacts(value, [1]),
    lambda client, value: client.add_contacts(value, [{"email": "a@example.test"}]),
])
def test_an_invalid_identifier_is_refused_before_a_request(call, value):
    with pytest.raises(PathSegmentRefused):
        call(MinariClient(api_key="k"), value)
