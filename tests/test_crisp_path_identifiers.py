"""Identifiers placed in the paths of the Crisp client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.crisp.client import CrispClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return CrispClient(token_identifier="i", token_key="k", website_id="w-1")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.change_conversation_state(v, "resolved"),
    lambda c, v: c.set_conversation_segments(v, ["vip"]),
    lambda c, v: c.send_message(v, "hello"),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
