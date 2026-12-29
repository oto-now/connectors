"""Sellsy OAuth2 — the token calls, written once (API v2, login.sellsy.com).

Two grants, as the reference documents them (https://docs.sellsy.com/api/v2/,
section "Authentication"):

- **authorization code + PKCE (S256)** — a person signs in to Sellsy and consents to
  an OAuth client of type *public* (any Sellsy account) or *private* (one account).
  PKCE is REQUIRED by Sellsy on this flow. The code lives 10 minutes; the access
  token 24 hours; the refresh token 60 days. A refresh returns a NEW refresh token,
  which replaces the old one.
- **client credentials** — only a *personal* client (an access tied to one staff
  member) may use it.

Both go to the same token endpoint with a **JSON body** (the reference's examples),
never a query string: a secret in a URL ends up in exception messages and logs.
No refresh happens here on its own: the caller owns the storage of a rotated
refresh token, and must write it back before using the new access token.

The OAuth client (its id and secret) is always a parameter: this module describes the
protocol, never whose application it is.
"""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlencode

import requests

from ..common.credentials import require
from ..common.url_guard import pinned_session
from ..http.client import refuse_redirect

AUTHORIZE_URL = "https://login.sellsy.com/oauth2/authorization"
TOKEN_URL = "https://login.sellsy.com/oauth2/access-tokens"

#: Lifetime of an access token when the response does not say (reference: 24 h).
DEFAULT_EXPIRES_IN = 86400


class SellsyAuthError(RuntimeError):
    """The token endpoint refused, or answered something unreadable. The message never
    carries a secret, a code or a token."""

    def __init__(self, message: str, status_code: Optional[int] = None,
                 error: Optional[str] = None):
        super().__init__(message)
        self.status_code = status_code
        self.error = error


class SellsyGrantExpired(SellsyAuthError):
    """The authorization itself is dead (`invalid_grant`: refresh token expired after
    60 days unused, revoked, or replaced by a newer one): the person must sign in again.
    Distinct from `SellsyAuthError`, which can also be a wrong client id or secret — a
    configuration fault that must never be read as "reconnect"."""


@dataclass(frozen=True)
class SellsyGrant:
    access_token: str
    expires_in: int
    refresh_token: Optional[str] = None
    token_type: str = "Bearer"
    scope: Optional[str] = None


def authorize_url(client_id: str, redirect_uri: str, state: str, code_challenge: str) -> str:
    """The Sellsy sign-in page for this client. `code_challenge` = base64url(SHA-256 of
    the verifier), method S256. No `scope`: Sellsy grants the scopes ticked on the OAuth
    client itself."""
    params = {
        "response_type": "code",
        "client_id": require(client_id, "SELLSY_CLIENT_ID"),
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTHORIZE_URL}?{urlencode(params)}"


def _post(body: dict, *, session: Optional[Any], timeout: int) -> requests.Response:
    with pinned_session() if session is None else nullcontext(session) as http:
        resp = http.post(
            TOKEN_URL, json=body, timeout=timeout,
            allow_redirects=False,  # a 307/308 would replay the secret to another host
        )
    refuse_redirect(resp)
    return resp


def _grant(resp: requests.Response, *, what: str) -> SellsyGrant:
    """The grant in `resp`, or a refusal named WITHOUT echoing the body's tokens."""
    try:
        body = resp.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        body = {}
    if resp.status_code >= 400 or "error" in body:
        error = body.get("error")
        if isinstance(error, dict):  # API v2 error shape: {"error": {"code", "message"}}
            detail = error.get("message") or error.get("code")
            error = str(error.get("code") or "")
        else:
            detail = body.get("error_description") or body.get("message")
        text = " ".join(str(x) for x in (error, detail) if x) or f"HTTP {resp.status_code}"
        cls = SellsyGrantExpired if "invalid_grant" in text.lower() else SellsyAuthError
        raise cls(f"Sellsy refused the {what} (HTTP {resp.status_code}): {text}",
                  status_code=resp.status_code,
                  error=error if isinstance(error, str) else None)
    token = body.get("access_token")
    if not token:
        raise SellsyAuthError(f"Sellsy answered the {what} without an access_token "
                              f"(keys: {sorted(body)[:10]}).", status_code=resp.status_code)
    try:
        expires_in = int(body.get("expires_in") or DEFAULT_EXPIRES_IN)
    except (TypeError, ValueError):
        expires_in = DEFAULT_EXPIRES_IN
    return SellsyGrant(access_token=token, expires_in=expires_in,
                       refresh_token=body.get("refresh_token") or None,
                       token_type=body.get("token_type") or "Bearer",
                       scope=body.get("scope") or None)


def exchange_code(client_id: str, client_secret: Optional[str], code: str,
                  redirect_uri: str, code_verifier: str, *,
                  session: Optional[Any] = None, timeout: int = 30) -> SellsyGrant:
    """The code brought back to `redirect_uri` → access + refresh tokens.

    The reference's example sends no secret on this call (PKCE proves the caller);
    a confidential client may still send it, which OAuth servers accept, so it is
    sent when given."""
    body = {"grant_type": "authorization_code",
            "client_id": require(client_id, "SELLSY_CLIENT_ID"),
            "redirect_uri": redirect_uri, "code_verifier": code_verifier,
            "code": code}
    if client_secret:
        body["client_secret"] = client_secret
    return _grant(_post(body, session=session, timeout=timeout), what="code exchange")


def refresh(client_id: str, client_secret: str, refresh_token: str, *,
            session: Optional[Any] = None, timeout: int = 30) -> SellsyGrant:
    """A refresh token → a new access token AND a new refresh token. The old refresh
    token stops working: store the new one before anything else. A dead authorization
    raises `SellsyGrantExpired`."""
    body = {"grant_type": "refresh_token",
            "client_id": require(client_id, "SELLSY_CLIENT_ID"),
            "client_secret": require(client_secret, "SELLSY_CLIENT_SECRET"),
            "refresh_token": require(refresh_token, "SELLSY_REFRESH_TOKEN")}
    return _grant(_post(body, session=session, timeout=timeout), what="token refresh")


def client_credentials(client_id: str, client_secret: str, *,
                       session: Optional[Any] = None, timeout: int = 30) -> SellsyGrant:
    """A personal client's id and secret → an access token (no refresh token)."""
    body = {"grant_type": "client_credentials",
            "client_id": require(client_id, "SELLSY_CLIENT_ID"),
            "client_secret": require(client_secret, "SELLSY_CLIENT_SECRET")}
    return _grant(_post(body, session=session, timeout=timeout),
                  what="client credentials token")
