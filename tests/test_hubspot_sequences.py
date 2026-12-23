"""Séquences HubSpot (`_api/sequences.py`) : chemins, query et corps envoyés.

Mocke `requests.Session.request` comme `test_hubspot_client.py`. Deux familles de
chemins (par utilisateur avec `userId`, ou `serviceaccounts` sans) : c'est `user_id`
qui choisit, et ces tests le figent.
"""
from __future__ import annotations

import pytest

from oto.tools.common.errors import UpstreamHTTPError
from oto.tools.hubspot import client as hs
from oto.tools.hubspot._api.sequences import SEQUENCES_API_VERSION

ROOT = f"https://api.hubapi.com/automation/sequences/{SEQUENCES_API_VERSION}"


class _Resp:
    def __init__(self, status_code=200, body=None, headers=None):
        self.status_code = status_code
        self._body = {} if body is None else body
        self.content = b"x"
        self.text = str(self._body)
        self.headers = headers or {}

    def json(self):
        return self._body


@pytest.fixture()
def http(monkeypatch):
    seen = {"calls": [], "responses": [_Resp(200, {"ok": True})]}

    def fake_request(self, method, url, **kwargs):
        seen["calls"].append({"method": method, "url": url, **kwargs})
        q = seen["responses"]
        return q.pop(0) if len(q) > 1 else q[0]

    monkeypatch.setattr(hs.requests.Session, "request", fake_request)
    monkeypatch.setattr(hs.time, "sleep", lambda s: None)
    return seen


def _c():
    return hs.HubSpotClient(api_key="pat-test")


def test_list_without_user_reads_the_serviceaccounts_path(http):
    _c().list_sequences(limit=500, after="cur")
    call = http["calls"][0]
    assert (call["method"], call["url"]) == ("GET", f"{ROOT}/serviceaccounts/sequences")
    assert call["params"] == {"limit": 100, "after": "cur"}


def test_list_with_user_reads_the_per_user_path_with_user_id(http):
    _c().list_sequences(user_id=42, limit=10)
    call = http["calls"][0]
    assert call["url"] == ROOT
    assert call["params"] == {"limit": 10, "userId": "42"}


def test_get_follows_the_same_two_families(http):
    _c().get_sequence("555")
    _c().get_sequence("555", user_id="7")
    assert http["calls"][0]["url"] == f"{ROOT}/serviceaccounts/sequences/555"
    assert http["calls"][0]["params"] == {}
    assert http["calls"][1]["url"] == f"{ROOT}/555"
    assert http["calls"][1]["params"] == {"userId": "7"}


def test_enroll_sends_the_documented_body(http):
    _c().enroll_in_sequence(44, 33, "rep@acme.test", user_id="7")
    call = http["calls"][0]
    assert (call["method"], call["url"]) == ("POST", f"{ROOT}/enrollments")
    assert call["params"] == {"userId": "7"}
    assert call["json"] == {"sequenceId": "44", "contactId": "33", "senderEmail": "rep@acme.test"}


def test_enroll_without_user_uses_serviceaccounts_and_can_send_an_alias(http):
    _c().enroll_in_sequence("44", "33", "rep@acme.test", sender_alias_address="alias@acme.test")
    call = http["calls"][0]
    assert call["url"] == f"{ROOT}/serviceaccounts/enrollments"
    assert call["json"]["senderAliasAddress"] == "alias@acme.test"


def test_an_enrollment_5xx_is_not_replayed(http):
    http["responses"] = [_Resp(502, {"message": "bad gateway"})]
    with pytest.raises(UpstreamHTTPError) as e:
        _c().enroll_in_sequence("44", "33", "rep@acme.test")
    assert e.value.status_code == 502
    assert len(http["calls"]) == 1


def test_a_missing_scope_comes_back_typed(http):
    http["responses"] = [_Resp(403, {"category": "MISSING_SCOPES", "message": "no"})]
    with pytest.raises(UpstreamHTTPError) as e:
        _c().list_sequences()
    assert e.value.status_code == 403 and e.value.body["category"] == "MISSING_SCOPES"


def test_contact_enrollment_has_a_single_path(http):
    _c().get_contact_enrollment("33")
    call = http["calls"][0]
    assert (call["method"], call["url"]) == ("GET", f"{ROOT}/enrollments/contact/33")
