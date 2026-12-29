"""Identifiers placed in the paths of the Sellsy client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.sellsy.client import SellsyClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return SellsyClient(client_id="i", client_secret="s")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_record("companies", v),
    lambda c, v: c.unlink_contact_from_company(v, 2),
    lambda c, v: c.unlink_contact_from_company(1, v),
    lambda c, v: c.act("invoices", v, "validate"),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
