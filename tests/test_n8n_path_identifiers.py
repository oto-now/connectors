"""Identifiers placed in the paths of the n8n client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.n8n.client import N8nClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return N8nClient(api_key="k", base_url="https://n8n.example.test")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_workflow(v),
    lambda c, v: c.set_workflow_tags(v, []),
    lambda c, v: c.activate_workflow(v),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
