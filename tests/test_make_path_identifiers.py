"""Identifiers placed in the paths of the Make client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.make.client import MakeClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return MakeClient(api_token="k", base_url="https://eu1.make.com")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.run_scenario(v),
    lambda c, v: c.get_scenario_blueprint(v),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
