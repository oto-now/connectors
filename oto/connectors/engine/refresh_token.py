"""The exchange `oauth2_refresh_token`: the refresh token the account holds, with its client id and secret, for an access
token.

The account brings its own OAuth client and a refresh token issued to it (a self client): no consent runs. One `POST` to
`token_url` (or the address `token_urls` gives for a `choice` setting, `client_credentials.token_address`),
`grant_type=refresh_token` and `refresh_token`; the client id and secret in the body (`client_auth: body`) or in HTTP
Basic (`basic`); the body as a form (`token_request: form`) or JSON (`json`). No scope is sent: a refresh keeps the scopes
the token was issued with.

`invalid_grant` (the refresh token is revoked, expired or unknown), `invalid_client` (the client id or secret is
wrong, or belongs to another region of the vendor) and `invalid_code` (an additional token refusal code, used by a vendor
for a dead refresh token) mark the account `credential_rejected`; any other refusal is the
vendor's (`upstream_error`). A vendor that answers a refusal with a 2xx and an OAuth `error` in its body, without an
access token, is read the same way. A refusal names no value.
"""
from __future__ import annotations

from typing import Mapping, Optional

import requests

from . import tokens, transport
from .client_credentials import token_address
from .errors import TokenRefused
from .request import Form, Request, basic_header

#: The OAuth error codes that say the account's own values no longer authenticate.
REJECTED = ("invalid_grant", "invalid_client", "invalid_code")


def _refused(label: str):
    def refused(status: int, error: Optional[str]) -> TokenRefused:
        if error in REJECTED:
            return TokenRefused(f"{label} refused the refresh token or the client of this account ({error}): check its "
                                "client id, client secret and refresh token, or issue a new refresh token.",
                                status_code=status, error=error, marks_account="credential_rejected")
        said = f", {error}" if error else ""
        return TokenRefused(f"{label} refused the token request of this account (status {status}{said}). Retry later.",
                            status_code=status, error=error)
    return refused


def refresh_token_token(connector: dict, client_id: str, client_secret: str, refresh_token: str,
                        settings: Mapping[str, str], *, session: requests.Session, timeout_s: float,
                        pace_key: str) -> tokens.Token:
    """A fresh access token for the refresh token of the account."""
    auth = connector["auth"]
    address = token_address(connector, settings)
    pairs = [("grant_type", "refresh_token"), ("refresh_token", refresh_token)]
    headers: dict[str, str] = {}
    if auth["client_auth"] == "basic":
        headers["authorization"] = basic_header(client_id, client_secret)
    else:
        pairs += [("client_id", client_id), ("client_secret", client_secret)]
    body = Form(tuple(pairs)) if auth["token_request"] == "form" else dict(pairs)
    target = transport.Target(label=connector["label"], base_url=address.url, timeout_s=timeout_s,
                              pace_key=f"token:{pace_key}", guarded=address.guarded)
    request = Request(method="POST", path="", query=(), headers=headers, body=body)
    return tokens.exchange(session, target, request, refused=_refused(connector["label"]),
                           expires_in_default=auth.get("expires_in_default"), error_in_success=True)
