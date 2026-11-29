"""Kaspr 429: one bounded replay after `Retry-After`, then a named refusal with the delay.

A burst of enrichments that keeps firing into 429s burns credits into the next refusal (402). The client waits once
when Kaspr asks for a short pause, and otherwise raises `KasprRateLimited` so the caller stops. No real wait: the
client's sleep is replaced by a recorder."""
from __future__ import annotations

import pytest
import requests

from oto.tools.common.errors import UpstreamHTTPError
from oto.tools.kaspr import KasprRateLimited
from oto.tools.kaspr import client as km


class _Resp:
    def __init__(self, status_code: int, headers: dict | None = None, body: dict | None = None):
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body if body is not None else {"profile": {}}
        self.text = str(self._body)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)

    def json(self):
        return self._body


@pytest.fixture
def kaspr(monkeypatch):
    """Answers the queued responses in order; records the requests sent and the waits asked."""
    state = {"answers": [], "sent": 0, "slept": []}

    def fake_request(method, url, headers=None, **kwargs):
        state["sent"] += 1
        return state["answers"].pop(0)

    monkeypatch.setattr(km.requests, "request", fake_request)
    monkeypatch.setattr(km, "_sleep", state["slept"].append)
    return state


def test_a_429_then_a_200_waits_the_retry_after_once(kaspr):
    kaspr["answers"] = [_Resp(429, {"Retry-After": "3"}), _Resp(200, body={"profile": {"name": "x"}})]
    assert km.KasprClient(api_key="k").enrich_linkedin("jane-doe") == {"profile": {"name": "x"}}
    assert (kaspr["sent"], kaspr["slept"]) == (2, [3.0])


def test_a_429_without_retry_after_waits_the_default_once(kaspr):
    kaspr["answers"] = [_Resp(429), _Resp(200)]
    km.KasprClient(api_key="k").enrich_linkedin("jane-doe")
    assert (kaspr["sent"], kaspr["slept"]) == (2, [km.DEFAULT_RETRY_WAIT_S])


def test_a_429_that_persists_raises_the_named_refusal_with_its_delay(kaspr):
    kaspr["answers"] = [_Resp(429, {"Retry-After": "2"}), _Resp(429, {"Retry-After": "5"})]
    with pytest.raises(KasprRateLimited) as raised:
        km.KasprClient(api_key="k").enrich_linkedin("jane-doe")
    error = raised.value
    assert isinstance(error, UpstreamHTTPError)
    assert (error.status_code, error.retry_after, error.service) == (429, 5.0, "kaspr")
    assert error.response.status_code == 429  # as on the requests.HTTPError of any other status
    assert (kaspr["sent"], kaspr["slept"]) == (2, [2.0])


def test_a_retry_after_beyond_the_bound_is_raised_without_waiting(kaspr):
    kaspr["answers"] = [_Resp(429, {"Retry-After": "60"})]
    with pytest.raises(KasprRateLimited) as raised:
        km.KasprClient(api_key="k").enrich_linkedin("jane-doe")
    assert raised.value.retry_after == 60.0
    assert (kaspr["sent"], kaspr["slept"]) == (1, [])


def test_a_list_enriched_in_a_loop_stops_at_the_first_refusal(kaspr):
    """The library has no batch call: a caller looping over profiles sees the refusal on the first one that
    persists, and nothing further leaves."""
    kaspr["answers"] = [_Resp(200), _Resp(429, {"Retry-After": "1"}), _Resp(429, {"Retry-After": "1"})]
    client = km.KasprClient(api_key="k")
    done = []
    with pytest.raises(KasprRateLimited):
        for slug in ("a", "b", "c", "d"):
            client.enrich_linkedin(slug)
            done.append(slug)
    assert done == ["a"]
    assert kaspr["sent"] == 3 and kaspr["answers"] == []


def test_a_402_still_drops_the_phone_and_replays_once(kaspr):
    kaspr["answers"] = [_Resp(402), _Resp(200)]
    km.KasprClient(api_key="k").enrich_linkedin("jane-doe", data_to_get=["workEmail", "phone"])
    assert (kaspr["sent"], kaspr["slept"]) == (2, [])
