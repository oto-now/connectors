"""Identifiers placed in the paths of the Origami client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.origami.client import OrigamiClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return OrigamiClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_campaign(v, confirm=True),
    lambda c, v: c.launch_campaign(v),
    lambda c, v: c.upsert_rows(v, [{"email": "a@b.co"}], ["email"]),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
