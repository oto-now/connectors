"""Identifiers placed in the paths of the HelloStock client."""
import pytest
import requests

from oto.tools.hellostock.client import HelloStockAdminClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return HelloStockAdminClient(token="hs_test")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.update_demande_status(v, "closed"),
    lambda c, v: c.update_offre(v, status="closed"),
    lambda c, v: c.send_demande(v, [1]),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(ValueError):
        call(client, value)
