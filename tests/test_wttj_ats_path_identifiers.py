from unittest import mock

import pytest

from oto.tools.wttj_ats.client import WttjAtsClient
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/../b")


@pytest.fixture
def client():
    given = WttjAtsClient(api_key="k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.update_candidate(v, archived=True),
    lambda c, v: c.get_candidate(v),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
