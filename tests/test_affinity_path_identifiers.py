"""Identifiers placed in the paths of the Affinity client."""
import pytest
import requests

from oto.tools.affinity.client import AffinityClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return AffinityClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_note(v),
    lambda c, v: c.remove_list_entry(1, v),
    lambda c, v: c.update_person(v, first_name="Jane"),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(ValueError):
        call(client, value)
