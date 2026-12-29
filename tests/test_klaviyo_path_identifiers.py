from unittest import mock

import pytest

from oto.tools.klaviyo.client import KlaviyoClient
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/b")


@pytest.fixture
def client():
    given = KlaviyoClient(api_key="k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.remove_profiles_from_list(v, [{"type": "profile", "id": "P1"}]),
    lambda c, v: c.add_profiles_to_list(v, [{"type": "profile", "id": "P1"}]),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
