"""Identifiers placed in the paths of the Inqom client."""
import pytest
import requests

from oto.tools.inqom.client import InqomClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return InqomClient(client_id="i", client_secret="s", username="u", password="p")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.create_entries(v, [{"JournalId": 1}]),
    lambda c, v: c.get_accounting_document(1, v),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(ValueError):
        call(client, value)
