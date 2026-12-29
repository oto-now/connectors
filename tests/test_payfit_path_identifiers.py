"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.payfit import PayfitClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.cancel_absence(value),
    lambda client, value: client.create_contract(value, job_title="x", start_date="2026-01-01"),
    lambda client, value: client.set_provident_fund(value, provident_fund_contract_ids=["p1"]),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    monkeypatch.setattr(PayfitClient, "get_company_id", lambda self: "c1")
    with pytest.raises(PathSegmentRefused):
        call(PayfitClient(api_key="k"), value)
