"""Microsoft Graph transport, shared by every surface client (files, mail, calendar,
Teams): the person's Bearer token, the error contract, `@odata.nextLink` paging.

A delegated access token is obtained and refreshed by the consumer
(`auth.exchange_code` / `auth.refresh`); the clients only spend it. An expired one
surfaces as a 401 `UpstreamHTTPError`, a scope the grant lacks as a 403: refreshing
or reconnecting is the consumer's job.

A throttled read is retried: a GET answered 429 is sent again up to
`THROTTLED_RETRIES` times, each after the `Retry-After` of the answer when it is
`MAX_THROTTLED_WAIT_S` or less (`DEFAULT_RETRY_WAIT_S` when absent), plus a random part
of `THROTTLED_SPREAD_S` so that reads refused together do not come back together. A
longer wait is not taken. Graph serves few requests at a time per mailbox: when it
still answers 429 for that reason, the error is a `MailboxBusy`, which says to read one
at a time. A write answered 429 surfaces as is.

A passing gateway failure is retried once, on a read only: a GET answered 502, 503
or 504 is sent again, a single time, after the `Retry-After` of that answer when it
is `MAX_RETRY_WAIT_S` or less (`DEFAULT_RETRY_WAIT_S` when absent); a longer wait is
not taken and the answer surfaces as is. A write (POST, PATCH, PUT, DELETE) is never
sent twice, since it may have taken effect. The second answer, whatever it is, is the
one the caller gets: a second failure surfaces as an `UpstreamHTTPError`. Both retries
live in `GraphBase._send`, so they cover every page of `_paged` and the streamed
reads, whose status is known before any byte of the body is read.
"""
from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional

import requests

from ..common import UpstreamHTTPError, raise_for_upstream
from ..common.bounded_read import check_max_bytes, load_bounded
from ..common.credentials import require
from ..common.errors import retry_after_seconds
from ..common.path_segment import PathSegmentRefused, path_segment

_HTTP_TIMEOUT = (10, 120)  # (connect, read) — downloads can be large
BASE_URL = "https://graph.microsoft.com/v1.0"
DEFAULT_PAGE_SIZE = 200
RETRIED_STATUSES = frozenset({502, 503, 504})
MAX_RETRY_WAIT_S = 5.0
DEFAULT_RETRY_WAIT_S = 1.0
THROTTLED_RETRIES = 2
MAX_THROTTLED_WAIT_S = 10.0
THROTTLED_SPREAD_S = 1.0

# The pause before the retry; tests replace it with a recorder.
_sleep = time.sleep
_random = random.random


class MailboxBusy(UpstreamHTTPError):
    """Graph refused a read (429) because too many requests are open on this mailbox,
    and still did after the retries."""

    def __init__(self, error: UpstreamHTTPError):
        super().__init__(error.status_code, error.body, service=error.service,
                         method=error.method, url=error.url, retry_after=error.retry_after)
        self.args = ("Microsoft Graph HTTP 429: too many requests at the same time on this "
                     "mailbox (MailboxConcurrency). Read one item at a time, each after the "
                     "answer of the previous one, attachments included.",)


def _mailbox_busy(error: UpstreamHTTPError) -> bool:
    """Whether this is the refusal of a read by the limit of simultaneous requests."""
    detail = error.body.get("error") if isinstance(error.body, dict) else None
    message = detail.get("message") if isinstance(detail, dict) else None
    return (error.status_code == 429 and error.method in (None, "GET")
            and isinstance(message, str) and "mailboxconcurrency" in message.lower())


def named_refusal(error: UpstreamHTTPError) -> UpstreamHTTPError:
    """`error`, or the `MailboxBusy` it is."""
    return MailboxBusy(error) if _mailbox_busy(error) else error


def _raise_for_graph(resp: Any) -> None:
    try:
        raise_for_upstream(resp, service="microsoft")
    except UpstreamHTTPError as e:
        named = named_refusal(e)
        if named is e:
            raise
        raise named from e


def segment(value: str, name: str) -> str:
    """Validated identifier, as one URL path segment: every reserved character
    percent-encoded (Teams ids carry `:` and `@`)."""
    return path_segment(value, name, safe="")


def outlook_segment(value: str, name: str, *, slashes: str = "refused") -> str:
    """Validated Outlook identifier (folder, message, attachment, calendar, event):
    base64, whose `=` is percent-encoded. Microsoft does not say how it reads a `/`
    in one: a read sends it (`slashes="encoded"`), a write only through
    `GraphBase._written`."""
    return path_segment(value, name, slashes=slashes, safe="")


class GraphBase:
    """Microsoft Graph v1.0 on behalf of one person."""

    def __init__(self, access_token: Optional[str] = None, *,
                 session: Optional[requests.Session] = None):
        """
        Args:
            access_token: a delegated access token of the signed-in person (see
                `auth.exchange_code` / `auth.refresh`).
            session: the `requests.Session` every request goes out through (a
                transport the consumer controls); a new one by default. The token
                travels with each request, never set on a session given here.

        A missing token raises `MissingCredential`: the library never reads
        secrets on its own.
        """
        self._headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {require(access_token, 'MICROSOFT_ACCESS_TOKEN')}"}
        self.session = session if session is not None else requests.Session()

    def _url(self, path_or_url: str) -> str:
        return path_or_url if path_or_url.startswith("https://") else f"{BASE_URL}{path_or_url}"

    def _send(self, method: str, path_or_url: str, **kwargs: Any) -> requests.Response:
        """One request through `self.session`, the person's token with it; the answer
        as is, whatever its status (the caller checks it and closes a stream). A GET
        answered 502, 503, 504 or 429 is sent again (module doc)."""
        headers = {**self._headers, **(kwargs.pop("headers", None) or {})}
        url = self._url(path_or_url)

        def once() -> requests.Response:
            return self.session.request(method, url, headers=headers,
                                        timeout=_HTTP_TIMEOUT, **kwargs)

        resp = once()
        if method.upper() != "GET":
            return resp
        if resp.status_code in RETRIED_STATUSES:
            wait = retry_after_seconds(resp)
            if wait is not None and wait > MAX_RETRY_WAIT_S:
                return resp
            resp.close()  # nothing of its body was read: a stream is released, not replayed
            _sleep(DEFAULT_RETRY_WAIT_S if wait is None else wait)
            return once()
        for _ in range(THROTTLED_RETRIES):
            if resp.status_code != 429:
                break
            wait = retry_after_seconds(resp)
            if wait is not None and wait > MAX_THROTTLED_WAIT_S:
                break
            resp.close()
            _sleep((DEFAULT_RETRY_WAIT_S if wait is None else wait)
                   + THROTTLED_SPREAD_S * _random())
            resp = once()
        return resp

    def _request(self, method: str, path_or_url: str, **kwargs: Any) -> requests.Response:
        resp = self._send(method, path_or_url, **kwargs)
        _raise_for_graph(resp)
        return resp

    def _file(self, path: str, name: str, max_bytes: Optional[int], **kwargs: Any) -> bytes:
        """The bytes of a file; above `max_bytes`, `FileTooLarge` (no limit when None)."""
        check_max_bytes(max_bytes)
        resp = self._send("GET", path, stream=max_bytes is not None, **kwargs)
        load_bounded(resp, name, max_bytes)
        _raise_for_graph(resp)
        return resp.content

    def _json(self, method: str, path: str, **kwargs: Any) -> Any:
        resp = self._request(method, path, **kwargs)
        if resp.status_code == 204 or not (resp.content or b"").strip():
            return None
        return resp.json()

    def _written(self, collection: str, value: str, name: str) -> str:
        """The path of the Outlook object a write is about: `{collection}/{value}`.

        An identifier that holds a `/` is first read at this very path, and written
        only if Graph gives back an object of exactly this id: the proof that it read
        the `/` as part of the value. Any other identifier costs no request."""
        if not isinstance(value, str) or "/" not in value or "%" in value:
            return f"{collection}/{outlook_segment(value, name)}"
        path = f"{collection}/{outlook_segment(value, name, slashes='encoded')}"
        resp = self._send("GET", path, params={"$select": "id"}, allow_redirects=False)
        if resp.status_code >= 400 and resp.status_code not in (400, 404):
            _raise_for_graph(resp)
        try:
            read = resp.json() if resp.status_code == 200 else None
        except ValueError:
            read = None
        if not isinstance(read, dict) or "value" in read or read.get("id") != value:
            raise PathSegmentRefused(
                f"{name} holds a slash, and Microsoft did not give back the object of this very id: nothing was "
                "written. Take its current id from a list or a search, or make this change in Outlook.")
        return path

    def _paged(self, path: str, params: Optional[Dict[str, Any]] = None, *, limit: int,
               page_size: Optional[int] = DEFAULT_PAGE_SIZE, **kwargs: Any
               ) -> List[Dict[str, Any]]:
        """Follows `@odata.nextLink` until `limit` items are collected.

        `page_size` is the endpoint's `$top` ceiling (50 on Teams messages and
        chats), `None` for an endpoint that refuses `$top`. Extra `kwargs`
        (headers) go with every page.
        """
        if limit < 1:
            raise ValueError("limit must be ≥ 1")
        first = dict(params or {})
        if page_size is not None:
            first["$top"] = min(limit, page_size)
        items: List[Dict[str, Any]] = []
        page = self._json("GET", path, params=first, **kwargs)
        while True:
            items.extend((page or {}).get("value") or [])
            next_link = (page or {}).get("@odata.nextLink")
            if len(items) >= limit or not next_link:
                return items[:limit]
            page = self._json("GET", next_link, **kwargs)

    def get_me(self) -> Dict[str, Any]:
        """GET /me — the signed-in person (`id`, `displayName`, `mail`,
        `userPrincipalName`)."""
        return self._json("GET", "/me")
