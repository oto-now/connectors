from unittest import mock

import pytest

from oto.tools.typeform.client import TypeformClient
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/b")


@pytest.fixture
def client():
    given = TypeformClient("k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_form(v),
    lambda c, v: c.delete_responses(v, ["r1"]),
    lambda c, v: c.delete_webhook(v, "crm"),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


@pytest.mark.parametrize("value", ("..", ".", "", "a/.."))
def test_an_invalid_tag_is_refused_before_any_request(client, value):
    with pytest.raises(PathSegmentRefused):
        client.delete_webhook("f1", value)


@pytest.mark.parametrize("call", [
    lambda c: c.get_webhook("f1", None),
    lambda c: c.upsert_webhook("f1", None, url="https://hooks.example.test", enabled=True),
    lambda c: c.delete_webhook("f1", None),
])
def test_a_tag_is_required(client, call):
    with pytest.raises(ValueError, match="tag"):
        call(client)
