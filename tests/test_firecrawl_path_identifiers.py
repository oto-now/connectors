from unittest import mock

import pytest

from oto.tools.firecrawl.client import FirecrawlClient

REFUSED = ("..", ".", "", "a/b")


@pytest.fixture
def client():
    given = FirecrawlClient(api_key="k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.cancel_crawl(v),
    lambda c, v: c.extract_status(v),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(ValueError):
        call(client, value)
