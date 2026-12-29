"""The engine placed in the path of the Cloro client."""
import pytest
import requests

from oto.tools.cloro.client import CloroClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/b", "other"])
def test_an_engine_is_validated(monkeypatch, value):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    with pytest.raises(ValueError, match="provider"):
        CloroClient(api_key="k").monitor(value, "prompt")
