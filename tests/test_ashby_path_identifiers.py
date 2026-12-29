"""Identifiers placed in the paths of the Ashby client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.ashby.client import AshbyClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return AshbyClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.call(v, {"id": "1"}),
])
def test_an_endpoint_is_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
