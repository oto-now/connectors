"""Appels de jeton Sellsy (authorization code + PKCE, refresh, client_credentials)."""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from oto.tools.sellsy import auth


class _Resp:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body
        self.headers = {}

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class _Session:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def post(self, url, **kwargs):
        self.calls.append({"url": url, **kwargs})
        return self.resp


def test_authorize_url_carries_pkce_s256_and_no_scope():
    url = auth.authorize_url("cid", "https://app.example/cb", "st", "chal")
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == auth.AUTHORIZE_URL
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert q == {"response_type": "code", "client_id": "cid",
                 "redirect_uri": "https://app.example/cb", "state": "st",
                 "code_challenge": "chal", "code_challenge_method": "S256"}


def test_exchange_code_posts_json_with_verifier():
    s = _Session(_Resp(200, {"access_token": "a", "refresh_token": "r", "expires_in": 86400}))
    g = auth.exchange_code("cid", "sec", "the-code", "https://cb", "ver", session=s)
    assert g == auth.SellsyGrant(access_token="a", refresh_token="r", expires_in=86400)
    call = s.calls[0]
    assert call["url"] == auth.TOKEN_URL and "params" not in call and "data" not in call
    assert call["json"] == {"grant_type": "authorization_code", "client_id": "cid",
                            "client_secret": "sec", "redirect_uri": "https://cb",
                            "code_verifier": "ver", "code": "the-code"}
    assert call["allow_redirects"] is False


def test_refresh_returns_the_rotated_refresh_token():
    s = _Session(_Resp(200, {"access_token": "a2", "refresh_token": "r2", "expires_in": 3600}))
    g = auth.refresh("cid", "sec", "r1", session=s)
    assert (g.access_token, g.refresh_token, g.expires_in) == ("a2", "r2", 3600)
    assert s.calls[0]["json"]["grant_type"] == "refresh_token"
    assert s.calls[0]["json"]["refresh_token"] == "r1"


def test_invalid_grant_is_a_dead_authorization_without_echoing_tokens():
    s = _Session(_Resp(400, {"error": "invalid_grant", "error_description": "expired"}))
    with pytest.raises(auth.SellsyGrantExpired) as e:
        auth.refresh("cid", "sec", "r-secret-value", session=s)
    assert "r-secret-value" not in str(e.value) and "sec" not in str(e.value).split()


def test_invalid_client_is_a_configuration_fault_not_a_dead_grant():
    s = _Session(_Resp(401, {"error": "invalid_client"}))
    with pytest.raises(auth.SellsyAuthError) as e:
        auth.refresh("cid", "bad", "r1", session=s)
    assert not isinstance(e.value, auth.SellsyGrantExpired)
    assert e.value.status_code == 401


def test_missing_access_token_is_named():
    s = _Session(_Resp(200, {"token_type": "Bearer"}))
    with pytest.raises(auth.SellsyAuthError, match="without an access_token"):
        auth.client_credentials("cid", "sec", session=s)


def test_expires_in_defaults_to_a_day():
    s = _Session(_Resp(200, {"access_token": "a"}))
    assert auth.client_credentials("cid", "sec", session=s).expires_in == 86400
