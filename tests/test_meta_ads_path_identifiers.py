"""Identifiers placed in the paths of the Meta Ads client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.meta_ads.client import MetaAdsClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return MetaAdsClient("token")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.start_insights_report(v),
    lambda c, v: c.get_report_insights(v),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
