from unittest import mock

import pytest

from oto.tools.stripe.client import StripeClient
from oto.tools.common.path_segment import PathSegmentRefused

REFUSED = ("..", ".", "", "a/b")


@pytest.fixture
def client():
    given = StripeClient(api_key="k")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        yield given


@pytest.mark.parametrize("value", REFUSED)
@pytest.mark.parametrize("call", [
    lambda c, v: c.update_customer(v, name="A"),
    lambda c, v: c.update_invoice(v, description="A"),
])
def test_an_invalid_identifier_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


@pytest.mark.parametrize("value", ("..", ".", "", "a/.."))
@pytest.mark.parametrize("call", [
    lambda c, v: c.update_coupon(v, name="A"),
    lambda c, v: c.update_product(v, name="A"),
])
def test_an_invalid_chosen_id_is_refused_before_any_request(client, call, value):
    with pytest.raises(PathSegmentRefused):
        call(client, value)


@pytest.mark.parametrize("call, path", [
    (lambda c, v: c.update_coupon(v, name="A"), "/v1/coupons/a%20b%2010%25"),
    (lambda c, v: c.update_product(v, name="A"), "/v1/products/a%20b%2010%25"),
])
def test_a_chosen_id_is_encoded(client, call, path):
    with mock.patch.object(client, "_post", return_value={}) as sent:
        call(client, "a b 10%")
    assert sent.call_args.args[0] == path
