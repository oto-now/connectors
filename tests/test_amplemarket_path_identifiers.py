from unittest import mock

import pytest

from oto.tools.amplemarket.client import AmplemarketClient
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/b")


@pytest.fixture
def client():
    given = AmplemarketClient(api_key="k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.cancel_person_enrichment(v),
    lambda c, v: c.skip_task(v),
    lambda c, v: c.update_mailbox_daily_limit(v, 10),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)
