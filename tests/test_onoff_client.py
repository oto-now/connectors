"""Contrat du client Onoff Business (API publique, clé en `x-api-key`) ; sa concordance avec la description :
`test_onoff_description.py`.

Mocke `requests.Session.request`. Ce qui est propre au transport : la clé en en-tête seulement, jamais dans l'adresse ;
aucune redirection suivie ; un 429 rejoué deux fois au plus, puis rendu ; un 200 vide rendu `{}` ; un succès illisible
qui n'est pas pris pour un refus ; un refus de l'API traduit en `UpstreamHTTPError` ; les corps des gestes, tels
qu'Onoff les attend.
"""
from __future__ import annotations

import json

import pytest
import requests

from oto.tools.common.credentials import MissingCredential
from oto.tools.common.errors import UpstreamHTTPError
from oto.tools.onoff import client as oc
from oto.tools.onoff.client import OnoffClient, OnoffUnreadable

PHONE = [{"type": "mobile", "phoneNumber": "+33639980000"}]


class _Resp:
    def __init__(self, status_code: int = 200, body=None, raw: bytes | None = None, headers=None):
        self.status_code = status_code
        self.content = raw if raw is not None else (b"" if body is None else json.dumps(body).encode())
        self.text = self.content.decode("utf-8", "replace")
        self.headers = headers or {}

    def json(self):
        return json.loads(self.content)


@pytest.fixture()
def sent(monkeypatch):
    seen = {"calls": [], "responses": [], "waits": []}

    def fake_request(self, method, url, **kwargs):
        seen["calls"].append({"method": method, "url": url, **kwargs, "headers": dict(self.headers)})
        return seen["responses"].pop(0) if seen["responses"] else _Resp()

    monkeypatch.setattr(requests.Session, "request", fake_request)
    monkeypatch.setattr(oc, "_sleep", seen["waits"].append)
    return seen


@pytest.fixture()
def cli():
    return OnoffClient(api_key=" ONOFF_KEY ")


# --- compte et transport ---------------------------------------------------------


def test_the_key_is_required():
    with pytest.raises(MissingCredential):
        OnoffClient(api_key=None)


def test_the_key_goes_in_the_header_only(cli, sent):
    cli.list_contacts("23423", search="Jane")
    [call] = sent["calls"]
    assert call["headers"]["x-api-key"] == "ONOFF_KEY"
    assert "ONOFF_KEY" not in call["url"] and "ONOFF_KEY" not in str(call.get("params"))
    assert call["allow_redirects"] is False and call["timeout"] == oc._HTTP_TIMEOUT


def test_the_probe_is_a_get_without_arguments(cli, sent):
    sent["responses"].append(_Resp(body={"callTags": []}))
    assert cli.list_call_tags() == {"callTags": []}
    [call] = sent["calls"]
    assert (call["method"], call["url"]) == ("GET", "https://public-apigateway.onoffapp.net/api/v1/calls/tags")
    assert call["params"] is None and call["json"] is None


def test_an_empty_200_is_an_empty_answer(cli, sent):
    assert cli.get_member("23423") == {}


def test_a_redirect_is_refused(cli, sent):
    sent["responses"].append(_Resp(302, headers={"Location": "https://elsewhere.example.test/"}))
    with pytest.raises(UpstreamHTTPError) as e:
        cli.get_call("c-1")
    assert e.value.service == "onoff" and len(sent["calls"]) == 1


@pytest.mark.parametrize("status", [400, 401, 403, 404, 500])
def test_a_refusal_raises_upstream_http_error_at_once(cli, sent, status):
    sent["responses"].append(_Resp(status, {"error": {"code": "x", "message": "nope"}}))
    with pytest.raises(UpstreamHTTPError) as e:
        cli.get_number("n-1")
    assert e.value.status_code == status and len(sent["calls"]) == 1


def test_a_429_is_replayed_twice_then_answers(cli, sent):
    sent["responses"] += [_Resp(429), _Resp(429), _Resp(body={"members": []})]
    assert cli.list_members() == {"members": []}
    assert len(sent["calls"]) == 3 and sent["waits"] == [1.0, 2.0]


def test_a_429_that_persists_is_raised(cli, sent):
    sent["responses"] += [_Resp(429), _Resp(429), _Resp(429), _Resp(body={})]
    with pytest.raises(UpstreamHTTPError) as e:
        cli.list_members()
    assert e.value.status_code == 429 and len(sent["calls"]) == 3


def test_a_success_that_is_not_json_is_unreadable_not_a_refusal(cli, sent):
    sent["responses"].append(_Resp(200, raw=b"<html>maintenance</html>"))
    with pytest.raises(OnoffUnreadable):
        cli.get_statistics("2026-11-01", "2026-12-01")


# --- requêtes et corps -----------------------------------------------------------


def test_calls_are_read_per_member_with_onoffs_query_names(cli, sent):
    cli.list_calls("23423", "2026-11-01", "2026-11-30", number_id="n-1", limit=50, offset="TOKEN")
    [call] = sent["calls"]
    assert call["url"] == oc.BASE_URL + "/api/v1/calls"
    assert call["params"] == {"memberIdRef": "23423", "startDate": "2026-11-01", "endDate": "2026-11-30",
                              "numberIdRef": "n-1", "limit": 50, "offset": "TOKEN"}


def test_numbers_filter_on_member_id_not_member_id_ref(cli, sent):
    cli.list_numbers("USED", member_id="23423", country_code="FR")
    [call] = sent["calls"]
    assert call["params"] == {"status": "USED", "memberId": "23423", "countryCode": "FR"}


def test_a_contact_goes_with_onoffs_keys_and_absent_fields_stay_absent(cli, sent):
    cli.create_contact("23423", PHONE, first_name="Jane")
    [call] = sent["calls"]
    assert (call["method"], call["url"]) == ("POST", oc.BASE_URL + "/api/v1/contacts")
    assert call["json"] == {"memberIdRef": "23423", "firstName": "Jane", "phoneNumbers": PHONE}


def test_update_contact_is_a_put_and_an_empty_company_clears_it(cli, sent):
    cli.update_contact("ct-1", "23423", PHONE, last_name="Doe", company_name="")
    [call] = sent["calls"]
    assert (call["method"], call["url"]) == ("PUT", oc.BASE_URL + "/api/v1/contacts/ct-1")
    assert call["json"] == {"memberIdRef": "23423", "lastName": "Doe", "phoneNumbers": PHONE, "companyName": ""}


def test_a_contact_needs_a_name_and_a_number(cli, sent):
    with pytest.raises(ValueError, match="first_name"):
        cli.create_contact("23423", PHONE)
    with pytest.raises(ValueError, match="phone_numbers"):
        cli.create_contact("23423", [], first_name="Jane")
    with pytest.raises(ValueError, match="phoneNumber"):
        cli.create_contact("23423", [{"number": "+336"}], first_name="Jane")
    assert sent["calls"] == []


def test_a_call_tag_takes_a_hex_colour_and_hidden_only_when_given(cli, sent):
    cli.create_call_tag("Urgent", "#FF0000")
    cli.update_call_tag("t-1", "Urgent", "#ff0000", hidden=True)
    create, update = sent["calls"]
    assert create["json"] == {"tagName": "Urgent", "tagColor": "#FF0000"}
    assert (update["method"], update["url"]) == ("PUT", oc.BASE_URL + "/api/v1/calls/tags/t-1")
    assert update["json"] == {"tagName": "Urgent", "tagColor": "#ff0000", "hidden": True}
    with pytest.raises(ValueError, match="RRGGBB"):
        cli.create_call_tag("Urgent", "red")


def test_an_id_never_leaves_its_path_segment(cli, sent):
    for call in (cli.get_member, cli.get_number, cli.get_call, cli.get_call_tag,
                 lambda v: cli.list_thread_messages(v, "23423"),
                 lambda v: cli.get_contact(v, "23423"),
                 lambda v: cli.update_contact(v, "23423", PHONE, first_name="Jane"),
                 lambda v: cli.update_call_tag(v, "Urgent", "#FF0000")):
        for bad in ("..", "a/b", "", "c-1\n", None, 12):
            with pytest.raises(ValueError):
                call(bad)
    assert sent["calls"] == []


def test_a_refusal_names_the_argument_never_its_value(cli, sent):
    for call in (lambda: cli.create_contact("23423", PHONE, email="jane.doe"),
                 lambda: cli.create_contact("23423", [{"phoneNumber": "jane.doe"}], first_name="J"),
                 lambda: cli.create_contact("23423", [{"number": "jane.doe"}], first_name="J"),
                 lambda: cli.create_contact("23423", PHONE, first_name="jane.doe" * 20),
                 lambda: cli.list_contacts("jane.doe")):
        with pytest.raises(ValueError) as e:
            call()
        assert "jane.doe" not in str(e.value)
    assert sent["calls"] == []


def test_an_unreadable_success_does_not_carry_its_body(cli, sent):
    sent["responses"].append(_Resp(200, raw=b"jane.doe: hello"))
    with pytest.raises(OnoffUnreadable) as e:
        cli.list_contacts("23423")
    assert "jane.doe" not in str(e.value)
