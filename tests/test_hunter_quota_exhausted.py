"""Hunter 429 (credits of the period exhausted): a typed, neutral refusal.

The key may be the caller's own or one a platform shares: only the consumer that resolved it knows, so the library
says what happened and never what to buy (Hunter's own `details` advise an upgrade, kept out of the message)."""
from __future__ import annotations

import pytest

from oto.tools.hunter import client as hunter_client


class _Response:
    def __init__(self, status_code: int, body: dict, headers: dict | None = None):
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.text = str(body)

    @property
    def ok(self) -> bool:
        return self.status_code < 400

    def json(self):
        return self._body


_USAGE_LIMIT = {"errors": [{"id": "too_many_requests", "code": 429,
                            "details": "You have reached your usage limit. Upgrade your plan if necessary."}]}


def _answer(monkeypatch, response: _Response) -> None:
    monkeypatch.setattr(hunter_client.requests, "get", lambda *a, **k: response)


def test_a_429_raises_quota_exhausted_neutral_on_who_may_act(monkeypatch):
    _answer(monkeypatch, _Response(429, _USAGE_LIMIT))
    with pytest.raises(hunter_client.HunterQuotaExhausted) as raised:
        hunter_client.HunterClient(api_key="k").email_finder("example.com", full_name="Jane Doe")
    error = raised.value
    assert isinstance(error, hunter_client.HunterError)
    assert (error.status_code, error.retryable, error.retry_after) == (429, False, None)
    assert "usage limit" in str(error) and "credits are exhausted" in str(error)
    for advice in ("upgrade", "plan if necessary", "provider", "own key"):
        assert advice not in str(error).lower(), advice
    assert error.detail == "You have reached your usage limit. Upgrade your plan if necessary."


def test_a_retry_after_sent_with_the_429_is_carried(monkeypatch):
    _answer(monkeypatch, _Response(429, _USAGE_LIMIT, {"Retry-After": "3600"}))
    with pytest.raises(hunter_client.HunterQuotaExhausted) as raised:
        hunter_client.HunterClient(api_key="k").account_info()
    assert raised.value.retry_after == 3600.0


def test_the_403_rate_limit_stays_a_retryable_hunter_error(monkeypatch):
    _answer(monkeypatch, _Response(403, {"errors": [{"details": "Too many requests"}]}))
    with pytest.raises(hunter_client.HunterError) as raised:
        hunter_client.HunterClient(api_key="k").account_info()
    assert not isinstance(raised.value, hunter_client.HunterQuotaExhausted)
    assert (raised.value.status_code, raised.value.retryable) == (403, True)


def test_the_described_429_message_is_neutral_too():
    import pathlib

    import yaml
    description = yaml.safe_load((pathlib.Path(__file__).resolve().parent.parent / "connectors" / "hunter"
                                  / "connector.yaml").read_text(encoding="utf-8"))
    messages = {e["message"] for e in description["connector"]["errors"] if e["status"] == 429}
    assert len(messages) == 1
    assert "upgrade" not in messages.pop().lower()
