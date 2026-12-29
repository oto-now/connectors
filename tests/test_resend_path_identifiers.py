"""Identifiers placed in the paths of the Resend client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.resend.client import ResendClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return ResendClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.remove_contact_from_segment("c-1", v),
    lambda c, v: c.add_contact_to_segment("c-1", v),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


@pytest.mark.parametrize("value", ["..", ".", ""])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_contact(v),
    lambda c, v: c.update_contact(v, first_name="Jane"),
    lambda c, v: c.remove_contact_from_segment(v, "s-1"),
])
def test_contacts_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


def test_an_upsert_validates_every_segment_first(client):
    with pytest.raises(PathSegmentRefused):
        client.upsert_contact("jane@example.test", first_name="Jane", segment_ids=["s-1", ".."])
