"""Identifiers placed in the paths of the Ninja client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.ninja.client import NinjaClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return NinjaClient(token="k", base_url="https://api.example.test")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_api_key(v),
    lambda c, v: c.set_api_key(v, "x"),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
