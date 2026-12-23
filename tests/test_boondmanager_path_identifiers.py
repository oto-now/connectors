from unittest import mock

import pytest

from oto.tools.boondmanager.client import BoondManagerClient


@pytest.mark.parametrize("value", ("..", ".", "", "a/b"))
@pytest.mark.parametrize("call", [
    lambda c, v: c.create(v, {"name": "A"}),
    lambda c, v: c.get_default(v),
    lambda c, v: c.get("contacts", v),
])
def test_an_invalid_identifier_is_refused_before_any_request(call, value):
    client = BoondManagerClient("c", "k", "u")
    with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("a request left")):
        with pytest.raises(ValueError):
            call(client, value)
