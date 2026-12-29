from unittest import mock

import pytest

from oto.tools.brevo.client import BrevoClient
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/b")


@pytest.fixture
def client():
    given = BrevoClient(api_key="k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.crm_update("deals", v, {"name": "A"}),
    lambda c, v: c.crm_link("companies", v, link_ids=["d1"]),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


@pytest.mark.parametrize("value", ("..", ".", "", "a/.."))
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_contact(v),
    lambda c, v: c.update_contact(v, attributes={"NOM": "A"}),
])
def test_an_invalid_contact_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


def test_a_contact_identifier_holds_a_percent_sign_never_a_slash(client):
    with mock.patch.object(client, "_request", return_value={}) as sent:
        client.delete_contact("a%b@example.test")
    assert sent.call_args.args == ("DELETE", "/contacts/a%25b@example.test")
    with pytest.raises(PathSegmentRefused):
        client.delete_contact("a/b@example.test")


@pytest.mark.parametrize("value", ("..", "", "a", "1/2", True, None, 1.5))
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_list(v),
    lambda c, v: c.update_campaign(v, name="A"),
    lambda c, v: c.update_template(v, subject="A"),
])
def test_an_invalid_number_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


@pytest.mark.parametrize("value", (12, "12", " 12 ", 12.0))
def test_a_number_is_accepted_as_an_integer_or_its_digits(client, value):
    with mock.patch.object(client, "_request", return_value={}) as sent:
        client.delete_list(value)
    assert sent.call_args.args == ("DELETE", "/contacts/lists/12")
