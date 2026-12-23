"""Identifiers placed in the paths of the SignWell client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.signwell.client import SignWellClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return SignWellClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_document(v),
    lambda c, v: c.delete_template(v),
    lambda c, v: c.delete_webhook(v),
    lambda c, v: c.send_document(v),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
