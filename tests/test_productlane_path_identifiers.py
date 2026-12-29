from unittest import mock

import pytest

from oto.tools.productlane.client import ProductlaneClient
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/b")


@pytest.fixture
def client():
    given = ProductlaneClient(api_key="k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_company(v),
    lambda c, v: c.delete_comment("t1", v),
    lambda c, v: c.remove_contact_from_company(v, "co_1"),
    lambda c, v: c.remove_contact_from_company("ct_1", v),
    lambda c, v: c.update_issue(v, {"title": "A"}),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
