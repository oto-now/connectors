from unittest import mock

import pytest

from oto.tools.salesforce import client as salesforce
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/b")


@pytest.fixture
def client():
    given = salesforce.SalesforceClient("i", "s", "r")
    given._access_token, given._instance_url = "t", "https://acme.my.salesforce.com"
    given._token_expires_at = float("inf")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.delete_record("Account", v),
    lambda c, v: c.delete_record(v, "001"),
    lambda c, v: c.update_record("Account", v, {"Name": "A"}),
    lambda c, v: c.upsert_record("Account", v, "x1", {"Name": "A"}),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


@pytest.mark.parametrize("value", ("..", ".", "", "a/.."))
def test_an_invalid_external_id_is_refused_before_any_request(client, value):
    with pytest.raises(PathSegmentRefused):
        client.upsert_record("Account", "Ref__c", value, {"Name": "A"})


def test_an_external_id_holds_a_percent_sign_never_a_slash(client):
    with mock.patch.object(client, "_request", return_value={}) as sent:
        client.upsert_record("Account", "Ref__c", "2026%7", {"Name": "A"})
    assert sent.call_args.args == ("PATCH", "sobjects/Account/Ref__c/2026%257")
    with pytest.raises(PathSegmentRefused):
        client.upsert_record("Account", "Ref__c", "2026/7", {"Name": "A"})
