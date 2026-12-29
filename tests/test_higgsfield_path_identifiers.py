"""Identifiers placed in the paths of the Higgsfield client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.higgsfield.client import HiggsfieldClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return HiggsfieldClient(api_key="id:secret")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_request(v),
    lambda c, v: c.cancel_request(v),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


@pytest.mark.parametrize("value", ["..", ".", "", "a//b", "a/../b"])
def test_a_model_is_validated(client, value):
    with pytest.raises(PathSegmentRefused):
        client.generate(value, {"prompt": "x"})
