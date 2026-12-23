from unittest import mock

import pytest

from oto.tools.promptwatch.client import PromptWatchClient
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/b")


@pytest.fixture
def client():
    given = PromptWatchClient(api_key="k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_monitor(v),
    lambda c, v: c.clear_content_publication(v),
    lambda c, v: c.rename_tag(v, "A"),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
