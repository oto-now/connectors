"""Identifiers placed in the paths of the Webflow client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.webflow.client import WebflowClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return WebflowClient(api_key="k", site_id="s1")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_items(v, ["i1"]),
    lambda c, v: c.delete_webhook(v),
    lambda c, v: c.delete_form_submission(v),
    lambda c, v: c.update_page(v, title="Home"),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
