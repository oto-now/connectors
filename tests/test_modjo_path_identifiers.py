"""Identifiers placed in the paths of the Modjo client."""
import pytest
import requests

from oto.tools.modjo.client import ModjoClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return ModjoClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.remove_call_tag(v, 1),
    lambda c, v: c.remove_call_tag(1, v),
    lambda c, v: c.add_call_tag(v, 1),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(ValueError):
        call(client, value)
