"""Identifiers placed in the paths of the Spott client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.spott.client import SpottClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return SpottClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.update_candidate(v, {"firstName": "x"}),
    lambda c, v: c.move_application(v, "stage-1"),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
