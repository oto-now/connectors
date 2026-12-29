from unittest import mock

import pytest

from oto.tools.allo.client import AlloClient
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/../b")


@pytest.fixture
def client():
    given = AlloClient(api_key="k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_dialing_queue(v),
    lambda c, v: c.remove_item_tag("cll-1", v),
    lambda c, v: c.delete_receptionist_file(v, "f1"),
    lambda c, v: c.update_person(v, name="A"),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
