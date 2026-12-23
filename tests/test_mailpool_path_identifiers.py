"""Identifiers placed in the paths of the Mailpool client."""
import pytest
import requests

from oto.tools.mailpool.client import MailpoolClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return MailpoolClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_spam_check(v),
    lambda c, v: c.set_dmarc_policy(v, "none"),
    lambda c, v: c.update_mailbox(v, first_name="Jane"),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(ValueError):
        call(client, value)
