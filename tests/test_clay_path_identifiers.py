"""Identifiers placed in the paths of the Clay client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.clay.client import ClayClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return ClayClient(api_key="k")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.run_routine(v, [{"id": "1", "inputs": {}}]),
    lambda c, v: c.start_batch_run(v, "file-1"),
    lambda c, v: c.create_batch_upload_url(v),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
