"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common import FieldFilter
from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.pennylane import PennylaneClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_invoice(value),
    lambda client, value: client.update_customer(value, name="x"),
    lambda client, value: client.match_transaction(value, 1),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(PennylaneClient(api_key="k", field_filter=FieldFilter()), value)
