"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.snitcher.client import SnitcherClient


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_custom_field("ws_1", value),
    lambda client, value: client.clear_custom_field_value("ws_1", value, "tier"),
    lambda client, value: client.remove_organisation_tag("ws_1", value, "vip"),
    lambda client, value: client.update_workspace(value, usage_limit=1),
])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(SnitcherClient(api_key="k"), value)
