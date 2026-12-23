"""Identifiers placed in the paths of the Recruitee client."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.recruitee.client import RecruiteeClient


@pytest.fixture()
def client(monkeypatch):
    def refuse(self, method, url, **kwargs):
        raise AssertionError(f"request sent: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", refuse)
    return RecruiteeClient(api_token="k", company_id="c1")


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda c, v: c.add_note(v, "hello"),
    lambda c, v: c.get_candidate(v),
])
def test_identifiers_are_validated(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
