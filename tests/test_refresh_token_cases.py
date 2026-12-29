"""Les cas communs du jeton de rafraîchissement (`connectors/_cases/refresh_token.yaml`), joués côté Python, une ligne par
cas.

Ils se jouent contre le moteur de la lib (`oto.connectors.engine`), qui échange le jeton de rafraîchissement du compte
devant un faux point de jeton (`engine_fake`), puis signe l'appel du jeton rendu, derrière `auth.prefix`, avec les
en-têtes du connecteur résolus sur les réglages du compte. Le paquet de l'hôte joue les mêmes cas, sortis par la fabrique
dans `ts/src/refresh-token-cases.ts`, contre son moteur.
"""
from __future__ import annotations

import pathlib
import re

import pytest
import yaml

import engine_fake
from fabrique import refresh_token_cases
from fabrique.descriptions import DescriptionError
from oto.connectors import engine
from oto.connectors.engine import tokens

LOADED = refresh_token_cases.load()
API = "https://api.example.test/v1"


@pytest.fixture
def clock(monkeypatch):
    """Le cache de jeton vide, et l'horloge du moteur réglée par le test."""
    monkeypatch.setattr(tokens, "TOKENS", tokens.TokenCache())
    now = [0.0]
    monkeypatch.setattr(tokens, "_now", lambda: now[0])
    return now


def _call(case: dict, vendor: engine_fake.Vendor):
    return engine.call(refresh_token_cases.description(case), "get_record", {"id": "r-1"}, credential=case["values"],
                       settings=case.get("setting_values"), session=engine_fake.session(vendor))


def _token_answer(case: dict) -> dict:
    answered = case["token_answer"]
    token_answer = {"status": answered["status"], "headers": answered["headers"]}
    if answered["body"] is not None:
        token_answer["json"] = answered["body"]
    return token_answer


@pytest.mark.parametrize("case", LOADED.cases, ids=[case["name"] for case in LOADED.cases])
def test_refresh_token_case_against_the_engine(case, clock):
    clock[0] = case["now"]
    outcome = case["outcome"]
    if "refusal" in outcome:
        vendor = engine_fake.Vendor(_token_answer(case))
        with pytest.raises(engine.TokenRefused) as refused:
            _call(case, vendor)
        assert ("credential_rejected" if refused.value.credential_rejected else "upstream_error") == outcome["refusal"]
        assert len(vendor.requests) == 1, "a redirect is never followed"
        for value in case["values"].values():
            assert value not in str(refused.value)
    else:
        vendor = engine_fake.Vendor(_token_answer(case), engine_fake.answer(200, {}))
        _call(case, vendor)
        api = engine_fake.sent(vendor.requests[1])
        assert api["url"] == f"{API}/records/r-1"
        assert {k: v for k, v in api["headers"].items() if k in outcome["headers"]} == outcome["headers"]
        (kept,) = [tokens.TOKENS.get(key) for key in tokens.TOKENS.keys()]
        assert kept.expires_at == outcome["expires_at"]
    request = case["token_request"]
    token = engine_fake.sent(vendor.requests[0])
    assert (token["method"], token["url"]) == ("POST", request["url"])
    assert token["headers"]["content-type"] == request["content_type"]
    assert token["headers"].get("authorization") == request.get("authorization")
    assert token["body"] == request["body"]
    assert token["query"] == [], "nothing of the token request goes in a query"


def test_a_kept_token_is_not_exchanged_again(clock):
    case = LOADED.cases[0]
    clock[0] = case["now"]
    vendor = engine_fake.Vendor(_token_answer(case), engine_fake.answer(200, {}), engine_fake.answer(200, {}))
    _call(case, vendor)
    _call(case, vendor)
    assert len(vendor.requests) == 3, "one exchange, two calls"


def test_a_401_is_replayed_once_on_a_fresh_token(clock):
    case = LOADED.cases[0]
    clock[0] = case["now"]
    vendor = engine_fake.Vendor(_token_answer(case), engine_fake.answer(401, {}), _token_answer(case),
                                engine_fake.answer(200, {}))
    _call(case, vendor)
    assert [engine_fake.sent(r)["url"] for r in vendor.requests] == [
        case["token_request"]["url"], f"{API}/records/r-1", case["token_request"]["url"], f"{API}/records/r-1"]


def test_the_cases_cover_the_mode():
    auths = [case["auth"] for case in LOADED.cases]
    assert {"prefix" in auth for auth in auths} == {True, False}
    assert {"token_urls" in auth for auth in auths} == {True, False}
    assert {auth["client_auth"] for auth in auths} == {"body", "basic"}
    assert {auth["token_request"] for auth in auths} == {"form", "json"}
    assert any(re.search(r"\{[a-z_]+\}", value) for case in LOADED.cases for value in case.get("headers", {}).values())
    assert {case["outcome"].get("refusal") for case in LOADED.cases} == {None, *refresh_token_cases.TOKEN_REFUSALS}
    assert any(case["token_answer"]["status"] == 200 and "refusal" in case["outcome"] for case in LOADED.cases)


def _write(tmp_path: pathlib.Path, mutate) -> pathlib.Path:
    data = yaml.safe_load(refresh_token_cases.CASES.read_text(encoding="utf-8"))
    mutate(data)
    path = tmp_path / "refresh_token.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def _case(data, name):
    return next(case for case in data["cases"] if case["name"] == name)


FIRST = LOADED.cases[0]["name"]
JSON = "bearer_by_default_basic_client_json_body"


@pytest.mark.parametrize("mutate, message", [
    (lambda d: _case(d, FIRST)["auth"].update(refresh_token="other"), "auth.refresh_token names 'other', which is not a credential field"),
    (lambda d: _case(d, FIRST)["credential"][2].update(secret=False), "auth.refresh_token names 'refresh_token', which must be a secret field"),
    (lambda d: _case(d, FIRST)["auth"].update(prefix="Bearer"), "does not match the description schema"),
    (lambda d: _case(d, FIRST)["auth"].update(scope="read"), "does not match the description schema"),
    (lambda d: _case(d, FIRST)["auth"].update(kind="oauth2_client_credentials"), "does not match the refresh token cases form"),
    (lambda d: _case(d, FIRST).update(headers={"X-Org-Id": "{org}"}), "headers.X-Org-Id cites {org}, which is not a declared setting"),
    (lambda d: _case(d, FIRST).pop("headers"), "setting(s) org_id cited by no URL, connector header nor call.query_settings"),
    (lambda d: _case(d, FIRST)["token_request"].update(url="https://other.example.test/token"), "token_request.url is not the token address"),
    (lambda d: _case(d, FIRST)["setting_values"].pop("org_id"), "setting_values give exactly one value to each setting"),
    (lambda d: _case(d, JSON)["token_request"].pop("authorization"), "token_request.authorization is given with client_auth basic"),
    (lambda d: _case(d, JSON)["token_request"].update(body="grant_type=refresh_token"), "token_request.body is a text for a form"),
    (lambda d: _case(d, JSON).update(name=FIRST), "declared twice"),
], ids=["refresh_token_not_a_field", "refresh_token_not_secret", "prefix_without_space", "scope", "kind",
        "header_cites_unknown", "setting_uncited", "request_elsewhere", "setting_value_missing", "basic_without_header",
        "json_body_as_text", "name_twice"])
def test_a_case_is_checked_like_a_description(tmp_path, mutate, message):
    with pytest.raises(DescriptionError, match=re.escape(message)):
        refresh_token_cases.load(_write(tmp_path, mutate))
