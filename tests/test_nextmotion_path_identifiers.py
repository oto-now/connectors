"""Identifiers placed in the paths of the Nextmotion client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.nextmotion.client import NextmotionClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return NextmotionClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_appointment(v),
    lambda c, v: c.delete_quote(v),
    lambda c, v: c.update_patient(v, body={"first_name": "x"}),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
