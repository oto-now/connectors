"""Twilio REST API client (https://www.twilio.com/docs/usage/api) — numbers,
calls, recordings, messages.

HTTP Basic auth, the Account SID (`AC…`) as user name and the account's Auth
Token as password. Every resource lives under
`https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/…`; the SID given at
construction is the account acted on (a subaccount's SID with the parent's
credentials works on these v2010 resources too).

## Protocol facts that shape a caller

- **Writes are form-encoded** (`application/x-www-form-urlencoded`), with
  PascalCase names; a list parameter (`StatusCallbackEvent`, `MediaUrl`) is the
  same name repeated. Reads answer JSON.
- **Pagination**: `PageSize` (1-1000, default 50); each page carries
  `next_page_uri`, a path to GET as is, null on the last page. `next_page`
  follows it, refusing any path outside this account, encoded or not.
- **Phone numbers are E.164** (`+33612345678`).
- **Recording media needs the credentials**: `recording_media` returns the
  audio bytes, read as a stream and capped (`RECORDING_MAX_BYTES`); the media
  URL is never handed out.
- **The account's Auth Token never comes back**: Twilio puts `auth_token` in
  an Account resource; it is removed from every object this client returns.
- **A number is billed for the whole month at purchase**, without proration
  on release.
- Errors carry `code` (a Twilio error number), `message` and `more_info`;
  they surface as `UpstreamHTTPError`, whose body keeps those keys and
  `status` only.
- **Transport**: an optional `session` (`requests.Session`) carries every
  request; the credentials travel in each request's headers, never on it.
"""
from __future__ import annotations

import base64
import io
import re
from typing import Any, Optional
from urllib.parse import unquote, urlsplit

import requests

from ..common.credentials import require
from ..common.errors import UpstreamHTTPError
from ..common.path_segment import path_segment as seg
from ._api._common import Form, form, page_size  # noqa: F401 — re-exported
from ._api.calls import CallsMixin
from ._api.messages import MessagesMixin
from ._api.numbers import NumbersMixin

_HTTP_TIMEOUT = (10, 60)  # (connect, read) — never an unbounded wait
BASE_URL = "https://api.twilio.com"
API_ROOT = "/2010-04-01"

_ACCOUNT_SID = re.compile(r"^AC[0-9a-fA-F]{32}$")
#: Keys of an Account resource that are credentials, removed from every return.
SECRET_FIELDS = ("auth_token",)
#: Keys of a Twilio error body kept in an `UpstreamHTTPError`; the rest is dropped.
ERROR_FIELDS = ("code", "status", "message", "more_info")
_ERROR_MESSAGE_MAX = 300
#: Largest recording media read, in bytes (about 1 h of dual-channel MP3).
RECORDING_MAX_BYTES = 64 * 1024 * 1024
_CHUNK = 64 * 1024
#: A path a list hands back as `next_page_uri`: resources of the account, `.json`.
_PAGE_PATH = re.compile(r"^(?:/[A-Za-z0-9_]+)+\.json$")


def _scrub(value: Any) -> Any:
    """`value` without the credential keys (`SECRET_FIELDS`), at any depth."""
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items() if k not in SECRET_FIELDS}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def _error_body(resp: Any) -> dict:
    """The kept part of an error body: `ERROR_FIELDS` of a JSON object, nothing else."""
    try:
        body = resp.json()
    except ValueError:
        return {}
    if not isinstance(body, dict):
        return {}
    kept = {k: body[k] for k in ERROR_FIELDS if k in body}
    if isinstance(kept.get("message"), str):
        kept["message"] = kept["message"][:_ERROR_MESSAGE_MAX]
    return kept


def _read_capped(resp: Any, max_bytes: int) -> bytes:
    """The body of a streamed response, refused past `max_bytes`."""
    declared = str(resp.headers.get("Content-Length") or "")
    if declared.isdigit() and int(declared) > max_bytes:
        resp.close()
        raise ValueError(f"The recording is {declared} bytes, over the {max_bytes} bytes read at most.")
    body = io.BytesIO()
    for chunk in resp.iter_content(_CHUNK):
        body.write(chunk)
        if body.tell() > max_bytes:
            resp.close()
            raise ValueError(f"The recording is over the {max_bytes} bytes read at most.")
    return body.getvalue()  # shares the buffer: the file is not held twice


def basic_signature(account_sid: str, auth_token: str) -> str:
    """`base64(account_sid:auth_token)` — the value that follows « Basic »."""
    return base64.b64encode(f"{account_sid}:{auth_token}".encode("utf-8")).decode("ascii")


class TwilioClient(NumbersMixin, CallsMixin, MessagesMixin):
    """Twilio REST API (v2010). Basic auth `account_sid:auth_token`."""

    BASE_URL = BASE_URL

    def __init__(self, account_sid: Optional[str] = None, auth_token: Optional[str] = None,
                 session: Optional[requests.Session] = None):
        """
        Args:
            account_sid: the Account SID (`AC` + 32 hex), Basic auth user name
                and the account acted on.
            auth_token: the account's Auth Token (Basic auth password). It also
                signs the webhooks Twilio sends for this account.
            session: the `requests.Session` every request goes through; a new
                one when absent. The credentials are never set on it.
        """
        self.account_sid = require(account_sid, "TWILIO_ACCOUNT_SID").strip()
        self.auth_token = require(auth_token, "TWILIO_AUTH_TOKEN")
        if not _ACCOUNT_SID.match(self.account_sid):
            raise ValueError("`account_sid` must be `AC` followed by 32 hexadecimal characters.")
        self.session = session if session is not None else requests.Session()
        # Credentials in the HEADER of each request only — never in the URL,
        # which ends up in exception messages, logs and error tracking, nor on
        # a session the consumer may share.
        self._headers = {
            "Authorization": f"Basic {basic_signature(self.account_sid, self.auth_token)}",
            "Accept": "application/json",
        }

    # --- transport ----------------------------------------------------------

    @property
    def account_path(self) -> str:
        return f"{API_ROOT}/Accounts/{seg(self.account_sid, 'account_sid')}"

    def _send(self, method: str, path: str, *, params: Optional[dict] = None,
              data: Optional[Form] = None, max_bytes: Optional[int] = None) -> Any:
        """One request. With `max_bytes`, the body is read as a stream and returned
        as bytes, refused past that size; otherwise as JSON without credentials."""
        raw = max_bytes is not None
        resp = self.session.request(method, self.BASE_URL + path, params=params, data=data,
                                    headers=self._headers, timeout=_HTTP_TIMEOUT, stream=raw)
        if resp.status_code >= 400:
            raise UpstreamHTTPError.from_response(resp, service="twilio", body=_error_body(resp))
        if raw:
            return _read_capped(resp, max_bytes)
        if resp.status_code == 204 or not resp.content:
            return {"deleted": True} if method == "DELETE" else {}
        return _scrub(resp.json())

    def _get(self, path: str, params: Optional[dict] = None) -> Any:
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        return self._send("GET", self.account_path + path, params=clean or None)

    def _post(self, path: str, data: Form) -> Any:
        return self._send("POST", self.account_path + path, data=list(data))

    def _delete(self, path: str) -> Any:
        return self._send("DELETE", self.account_path + path)

    # --- account ------------------------------------------------------------

    def get_account(self) -> dict:
        """The account: `friendly_name`, `status` (active, suspended, closed),
        `type` (Trial or Full). Free; the connection probe. The resource carries the
        account's `auth_token`: it is removed, as from every return."""
        return self._send("GET", self.account_path + ".json")

    def get_balance(self) -> dict:
        """The account balance: `balance` and `currency`. Subaccounts share
        their parent's balance."""
        return self._get("/Balance.json")

    def next_page(self, next_page_uri: str) -> dict:
        """The next page of a list, from its `next_page_uri`. Refused when the
        path leaves this account, encoded or not (the URI is data, never a free
        address): no scheme, host or fragment, a path of letters, digits and `_`
        segments under the account, ending in `.json`."""
        refused = ValueError("`next_page_uri` must be a path of this account returned by a list.")
        parts = urlsplit((next_page_uri or "").strip())
        if parts.scheme or parts.netloc or parts.fragment or "%" in parts.path:
            raise refused
        path = unquote(parts.path)
        prefix = self.account_path + "/"
        if not path.startswith(prefix) or not _PAGE_PATH.match(path[len(self.account_path):]):
            raise refused
        return self._send("GET", path + (f"?{parts.query}" if parts.query else ""))
