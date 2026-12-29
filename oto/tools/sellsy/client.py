"""Sellsy client — CRM + FR sales management (API v2, api.sellsy.com/v2).

Sellsy holds in a single account the CRM (companies, individuals, contacts,
opportunities) and the sales chain (quote → order → invoice → credit note,
payments, catalog). The v2 API is **uniform**: every resource exposes
`GET /x` (list), `POST /x/search` (filtered list), `GET|PUT|DELETE /x/{id}`,
`POST /x` (create) — hence a client built on generic verbs
(`list_records`, `search_records`, …) rather than one method per endpoint.

**Auth, two shapes** (`auth.py` holds the token calls):
- an **access token** from a person's consent (authorization code + PKCE, an OAuth
  client of type public or private): the caller passes `access_token=`, and
  optionally `renew_token=`, called with the token Sellsy just refused (401) and
  returning a fresh one — the caller owns the refresh token and its rotation;
- **client_credentials** of a *personal* access (client_id + client_secret). The
  token is cached **in process memory**, keyed by a hash of the id/secret pair: a
  multi-tenant backend therefore cannot serve one account's token to another, and
  nothing is written to disk.

**"Seek" pagination** (the one Sellsy recommends): the response carries
`pagination.offset` = opaque cursor of the next page, to be passed back as-is as
`offset`. `list_all` walks this cursor.

Quotas: Sellsy counts per second/minute/day/month, per Sellsy account and across
all its integrations, and returns 429; the remainder is readable in the
`X-Quota-Remaining-By-*` headers, exposed as `last_quota` after each call. A 429
is retried here whatever the method (it was not processed), and a 502/503/504 on
an idempotent request, within bounds (`_retry.py`): up to the next second with
jitter, up to the next minute (75 s per request by default, `max_retry_wait=`);
a day or month quota at zero fails at once (`SellsyQuotaExhausted`).

Docs: https://docs.sellsy.com/api/v2/

Requires: requests
"""
from __future__ import annotations

import hashlib
import random
import re
import threading
import time
from dataclasses import replace
from typing import Any, Callable, Dict, List, Optional

import requests

from ..common.plain_path import plain_path
from ..common.credentials import require
from ..common import raise_for_upstream
from ..common.path_segment import path_segment as seg
from ..common.errors import UpstreamHTTPError, retry_after_seconds
from . import auth as sellsy_auth
from ._retry import (RetryPolicy, SellsyQuotaExhausted, decide, read_quota)

# Per-process shared tokens: {hash(id+secret): (token, expires_at)}. The hash
# is the key — without the plaintext secret, one cannot pick up another
# account's token (the backend serves several orgs in the same process).
_TOKEN_CACHE: Dict[str, tuple] = {}

# A resource path, as Sellsy names them (`credit-notes`, `calendar-events`).
# Shape guardrail: never a dot, an empty segment or an escape out of the path.
_RESOURCE_RE = re.compile(r"[a-z][a-z0-9-]*(/[a-z][a-z0-9-]*)*")
# The same for a read, whose segments after the first may be a numeric id
# (`opportunities/pipelines/5/steps`). A write names its record in its own argument.
_READ_RESOURCE_RE = re.compile(r"[a-z][a-z0-9-]*(/([a-z][a-z0-9-]*|[0-9]+))*")


class SellsyClient:
    """Sellsy API v2 client — a consent's access token, or client_credentials."""

    AUTH_URL = sellsy_auth.TOKEN_URL
    BASE_URL = "https://api.sellsy.com/v2"

    def __init__(self, client_id: Optional[str] = None,
                 client_secret: Optional[str] = None, timeout: int = 30, *,
                 access_token: Optional[str] = None,
                 renew_token: Optional[Callable[[str], str]] = None,
                 retry: Optional[RetryPolicy] = None,
                 max_retry_wait: Optional[float] = None,
                 max_attempts: Optional[int] = None):
        """
        Args:
            client_id: Client ID of a personal API v2 access (client_credentials).
            client_secret: Associated Client Secret.
            timeout: HTTP timeout per call, in seconds.
            access_token: a Bearer from a person's consent (authorization code).
                Given, `client_id`/`client_secret` are not used.
            renew_token: with `access_token` — called with the token Sellsy refused
                (401), returns a new one; the call is replayed once with it.
            retry: bounds of the 429/5xx retries (`RetryPolicy()` by default).
            max_retry_wait: seconds one request may spend waiting on retries
                (`retry.max_total_wait`, 75 s by default: room for one wait to the
                next minute). Lower it when the caller cannot wait that long.
            max_attempts: attempts per request after a 5xx or a 429 without
                quota headers (`retry.max_attempts`).
        """
        self.timeout = timeout
        self._access_token = access_token or None
        self._renew_token = renew_token
        if self._access_token is None:
            self.client_id = require(client_id, "SELLSY_CLIENT_ID")
            self.client_secret = require(client_secret, "SELLSY_CLIENT_SECRET")
        else:
            self.client_id = self.client_secret = None
        policy = retry or RetryPolicy()
        if max_retry_wait is not None:
            policy = replace(policy, max_total_wait=float(max_retry_wait))
        if max_attempts is not None:
            policy = replace(policy, max_attempts=int(max_attempts))
        self.retry = policy
        self.session = requests.Session()
        # Remaining quotas of the LAST call (X-Quota-Remaining-By-*), useful for
        # deciding on a batch: Sellsy counts even requests that error out.
        self.last_quota: Dict[str, int] = {}
        # Seconds waited on retries by all requests of this client (a counter; the
        # bound, `retry.max_total_wait`, applies to each request).
        self.waited = 0.0
        self._lock = threading.Lock()
        self._sleep = time.sleep
        self._clock = time.time
        self._rand = random.random

    # --- auth ---------------------------------------------------------------

    @property
    def _cache_key(self) -> str:
        digest = hashlib.sha256(
            f"{self.client_id}:{self.client_secret}".encode()).hexdigest()
        return digest

    def access_token(self) -> str:
        """Valid Bearer token — the consent's one, or a client_credentials token
        taken from the memory cache, otherwise freshly minted."""
        if self._access_token is not None:
            return self._access_token
        now = time.time()
        cached = _TOKEN_CACHE.get(self._cache_key)
        if cached and cached[1] > now + 60:
            return cached[0]
        try:
            grant = sellsy_auth.client_credentials(
                self.client_id, self.client_secret, session=self.session,
                timeout=self.timeout)
        except sellsy_auth.SellsyAuthError as e:
            if e.status_code is not None and e.status_code >= 400:
                raise UpstreamHTTPError(e.status_code, str(e), service="sellsy",
                                        method="POST", url=self.AUTH_URL) from None
            raise ValueError(str(e)) from None
        _TOKEN_CACHE[self._cache_key] = (grant.access_token, now + grant.expires_in)
        return grant.access_token

    def invalidate_token(self) -> bool:
        """Forget the current token (401: it may have been revoked early). Returns
        whether a new one can be obtained for a replay."""
        if self._access_token is None:
            _TOKEN_CACHE.pop(self._cache_key, None)
            return True
        if self._renew_token is None:
            return False
        self._access_token = self._renew_token(self._access_token) or None
        return self._access_token is not None

    # --- transport ----------------------------------------------------------

    def request(self, method: str, path: str, *, params: Optional[dict] = None,
                json: Optional[dict] = None, retry_auth: bool = True,
                idempotent: Optional[bool] = None) -> Any:
        """Raw call to the v2 API. Returns the parsed JSON (or `{}` on 204).

        - a 401 drops the token and replays ONCE with a new one (revoked before its
          announced expiry);
        - a 429 is retried, and a 502/503/504 when the request is idempotent
          (`idempotent=None` = decided by the method; a POST that only reads, like
          `/search`, passes `True`), within `self.retry` (`_retry.py`).
        """
        url = f"{self.BASE_URL}/{plain_path(path.removeprefix('/'), 'path')}"
        retries: Dict[str, int] = {}
        waited = 0.0
        while True:
            resp = self.session.request(
                method, url,
                params=self._encode_params(params),
                json=json,
                headers={"Authorization": f"Bearer {self.access_token()}",
                         "Accept": "application/json"},
                timeout=self.timeout,
            )
            self._read_quota(resp)
            if resp.status_code == 401 and retry_auth:
                retry_auth = False
                if self.invalidate_token():
                    continue  # a re-auth is not a retry
            if resp.status_code not in (429, 502, 503, 504):
                break
            decision = decide(
                status=resp.status_code, method=method, idempotent=idempotent,
                retries=retries, headers=resp.headers,
                retry_after=retry_after_seconds(resp), now=self._clock(),
                budget_left=max(0.0, self.retry.max_total_wait - waited),
                policy=self.retry, rand=self._rand)
            if decision.wait is None:
                if resp.status_code == 429:
                    raise self._quota_error(url, method, decision)
                break
            retries[decision.kind] = retries.get(decision.kind, 0) + 1
            self._sleep(decision.wait)
            waited += decision.wait
            with self._lock:
                self.waited += decision.wait
        raise_for_upstream(resp, service="sellsy")
        return resp.json() if resp.content else {}

    def _quota_error(self, url: str, method: str, decision) -> SellsyQuotaExhausted:
        window = decision.window
        if window in ("day", "month"):
            adj = "daily" if window == "day" else "monthly"
            detail = (f"the Sellsy account's {adj} API quota is used up "
                      "(shared by all its integrations): no retry can succeed before "
                      f"the {window} ends")
        elif window == "minute" and decision.retry_after is not None:
            resets = time.strftime("%H:%M:%S UTC", time.gmtime(
                self._clock() + decision.retry_after))
            detail = ("the Sellsy account's per-minute API quota is used up (shared by "
                      f"all its integrations): it resets at {resets}, in about "
                      f"{int(decision.retry_after) + 1} s — longer than this call may "
                      "wait")
        elif decision.retry_after is not None:
            detail = (f"Sellsy API quota exhausted{f' for this {window}' if window else ''}"
                      f" — retry in about {int(decision.retry_after) + 1} s")
        else:
            detail = "Sellsy API quota exhausted, retries used up"
        return SellsyQuotaExhausted(
            429, {"message": detail, "remaining": dict(self.last_quota)},
            service="sellsy", method=method, url=url,
            retry_after=decision.retry_after, window=window)

    def _read_quota(self, resp) -> None:
        self.last_quota = read_quota(getattr(resp, "headers", None) or {})

    @staticmethod
    def _encode_params(params: Optional[dict]) -> Optional[dict]:
        """Drops `None`s and passes lists in PHP style (`embed[]=company`).

        Sellsy expects `field[]=id&field[]=name`, not `field=id,name`: a Python
        list encoded without brackets would be ignored SILENTLY (all fields
        would come back, or the embed would be missing) — hence the rewrite here.
        """
        if not params:
            return None
        out: Dict[str, Any] = {}
        for key, value in params.items():
            if value is None:
                continue
            if isinstance(value, (list, tuple)):
                if not value:
                    continue
                out[f"{key}[]"] = list(value)
            elif isinstance(value, bool):
                out[key] = "true" if value else "false"
            else:
                out[key] = value
        return out

    @staticmethod
    def _resource(resource: str, name: str = "resource", *, read: bool = False) -> str:
        shape = _READ_RESOURCE_RE if read else _RESOURCE_RE
        if not shape.fullmatch(resource or ""):
            raise ValueError(f"invalid Sellsy resource name: {resource!r}")
        return seg(resource, name, slashes="kept")

    def _listing_params(self, *, limit=None, offset=None, order=None,
                        direction=None, fields=None, embed=None,
                        extra: Optional[dict] = None) -> dict:
        # `field` (singular) is indeed the projection parameter name on the
        # Sellsy side — `fields` would be ignored without error.
        params = {"limit": limit, "offset": offset, "order": order,
                  "direction": direction, "field": fields, "embed": embed}
        params.update(extra or {})
        return params

    # --- generic CRUD -------------------------------------------------------

    def list_records(self, resource: str, *, limit: Optional[int] = None,
                     offset: Any = None, order: Optional[str] = None,
                     direction: Optional[str] = None,
                     fields: Optional[List[str]] = None,
                     embed: Optional[List[str]] = None,
                     extra_params: Optional[dict] = None) -> dict:
        """`GET /{resource}` — paginated list.

        Args:
            resource: Sellsy resource (`companies`, `invoices`, `credit-notes`…).
            limit: page size (max 100 on the API side, default 25).
            offset: `pagination.offset` cursor from the previous page ("seek"
                method, recommended) or an integer skip.
            order / direction: sort field and direction (`asc` | `desc`).
            fields: projection (`["id", "name"]`) — greatly shrinks the response.
            embed: related objects to include (`["company", "smart_tags"]`).

        Returns: `{pagination: {limit, count, total, offset}, data: [...]}`.
        """
        return self.request("GET", self._resource(resource, read=True),
                            params=self._listing_params(
                                limit=limit, offset=offset, order=order,
                                direction=direction, fields=fields, embed=embed,
                                extra=extra_params))

    def search_records(self, resource: str, filters: Optional[dict] = None, *,
                       limit: Optional[int] = None, offset: Any = None,
                       order: Optional[str] = None,
                       direction: Optional[str] = None,
                       fields: Optional[List[str]] = None,
                       embed: Optional[List[str]] = None) -> dict:
        """`POST /{resource}/search` — filtered list, same response shape.

        Args:
            filters: resource filters, passed as-is in
                `{"filters": {...}}` (e.g. `{"name": "acme"}`, `{"status":
                ["draft"]}`, `{"created": {"start": "...", "end": "..."}}`).
        """
        return self.request("POST", f"{self._resource(resource)}/search",
                            params=self._listing_params(
                                limit=limit, offset=offset, order=order,
                                direction=direction, fields=fields, embed=embed),
                            json={"filters": filters or {}}, idempotent=True)

    def list_all(self, resource: str, *, filters: Optional[dict] = None,
                 limit: int = 100, max_pages: int = 10,
                 fields: Optional[List[str]] = None,
                 embed: Optional[List[str]] = None,
                 extra_params: Optional[dict] = None) -> dict:
        """Walks the "seek" pagination and concatenates the pages.

        Args:
            filters: if provided, goes through `POST /search`; otherwise `GET`.
            max_pages: page ceiling (bounds the cost: each page = 1 request
                counted against the quota).

        Returns: `{data: [...], pages, truncated}` — `truncated=True` when the
            ceiling cut it off before the end.
        """
        rows: List[Any] = []
        offset: Any = None
        pages = 0
        truncated = False
        while pages < max_pages:
            if filters is not None:
                page = self.search_records(resource, filters, limit=limit,
                                           offset=offset, fields=fields,
                                           embed=embed)
            else:
                page = self.list_records(resource, limit=limit, offset=offset,
                                         fields=fields, embed=embed,
                                         extra_params=extra_params)
            chunk = page.get("data") or []
            rows.extend(chunk)
            pages += 1
            pagination = page.get("pagination") or {}
            offset = pagination.get("offset")
            if not chunk or offset is None or len(rows) >= (pagination.get("total") or 0):
                break
        else:
            truncated = True
        return {"data": rows, "pages": pages, "truncated": truncated}

    def get_record(self, resource: str, record_id: Any, *,
                   fields: Optional[List[str]] = None,
                   embed: Optional[List[str]] = None) -> dict:
        """`GET /{resource}/{id}` — the full record of an object."""
        return self.request("GET", f"{self._resource(resource, read=True)}/{seg(record_id, 'record_id')}",
                            params={"field": fields, "embed": embed})

    def create_record(self, resource: str, payload: dict, *,
                      embed: Optional[List[str]] = None,
                      verify: Optional[bool] = None) -> dict:
        """`POST /{resource}` — creation.

        Args:
            verify: `True` = validation only, nothing is persisted (dry run
                of a payload before actually creating).
        """
        return self.request("POST", self._resource(resource), json=payload,
                            params={"embed": embed, "verify": verify})

    def update_record(self, resource: str, record_id: Any, payload: dict, *,
                      embed: Optional[List[str]] = None) -> dict:
        """`PUT /{resource}/{id}` — update (provided fields only)."""
        return self.request("PUT", f"{self._resource(resource)}/{seg(record_id, 'record_id')}",
                            json=payload, params={"embed": embed})

    def patch_record(self, resource: str, record_id: Any, payload: dict, *,
                     only: Optional[List[str]] = None) -> dict:
        """`PATCH /{resource}/{id}` — partial update (opportunities).

        Sellsy requires `only[]` = the fields being written; defaults to the
        payload's keys.
        """
        return self.request("PATCH", f"{self._resource(resource)}/{seg(record_id, 'record_id')}",
                            json=payload,
                            params={"only": list(only or payload)})

    def delete_record(self, resource: str, record_id: Any) -> dict:
        """`DELETE /{resource}/{id}` — deletion."""
        return self.request("DELETE", f"{self._resource(resource)}/{seg(record_id, 'record_id')}")

    # --- sub-resources & actions -------------------------------------------

    def list_sub(self, resource: str, record_id: Any, sub: str, *,
                 limit: Optional[int] = None, offset: Any = None,
                 embed: Optional[List[str]] = None) -> dict:
        """`GET /{resource}/{id}/{sub}` — attached objects.

        E.g. contacts of a company, payments of an invoice, credit notes of an invoice.
        """
        return self.request(
            "GET", f"{self._resource(resource, read=True)}/{seg(record_id, 'record_id')}/{self._resource(sub, 'sub', read=True)}",
            params={"limit": limit, "offset": offset, "embed": embed})

    def act(self, resource: str, record_id: Any, action: str, *,
            payload: Optional[dict] = None, method: str = "POST") -> dict:
        """`POST|PUT|PATCH /{resource}/{id}/{action}` — business verb.

        Covers `validate` (invoice/credit note), `status` (quote, PUT only),
        `convert` (prospect → client, body `{"target": ...}`), `step-rank`
        (opportunity, PATCH only), `payments` (collection on a third party).

        A write always carries a JSON body (`{}` when no payload): Sellsy
        refuses a write without one.
        """
        if payload is None and method.upper() != "GET":
            payload = {}
        return self.request(
            method,
            f"{self._resource(resource)}/{seg(record_id, 'record_id')}/{self._resource(action, 'action')}",
            json=payload)

    def get_custom_fields(self, resource: str, record_id: Any) -> dict:
        """`GET /{resource}/{id}/custom-fields` — custom fields of the record."""
        return self.request(
            "GET", f"{self._resource(resource, read=True)}/{seg(record_id, 'record_id')}/custom-fields")

    def set_custom_fields(self, resource: str, record_id: Any,
                          values: List[dict]) -> dict:
        """`PUT /{resource}/{id}/custom-fields` — writes custom fields.

        Args:
            values: `[{"id": <field id>, "value": <value>}, …]` — the id is read
                from `GET /custom-fields` (the account's reference list).
        """
        return self.request(
            "PUT", f"{self._resource(resource)}/{seg(record_id, 'record_id')}/custom-fields",
            json={"custom_fields": values})

    def link_contact_to_company(self, company_id: Any, contact_id: Any, *,
                                payload: Optional[dict] = None) -> dict:
        """`POST /companies/{id}/contacts/{contactId}` — attaches a contact."""
        return self.request("POST", f"companies/{seg(company_id, 'company_id')}/contacts/{seg(contact_id, 'contact_id')}",
                            json=payload or {})

    def unlink_contact_from_company(self, company_id: Any,
                                    contact_id: Any) -> dict:
        """`DELETE /companies/{id}/contacts/{contactId}` — detaches a contact."""
        return self.request(
            "DELETE", f"companies/{seg(company_id, 'company_id')}/contacts/{seg(contact_id, 'contact_id')}")

    # --- cross-object search & reference data -------------------------------

    def global_search(self, q: str, *, types: Optional[List[str]] = None,
                      limit: Optional[int] = None,
                      archived: Optional[bool] = None) -> dict:
        """`GET /search` — full-text search across all object types.

        Args:
            types: restricts to the wanted types (`company`, `company.client`,
                `individual`, `contact`, `opportunity`, `item`…).
        """
        return self.request("GET", "search",
                            params={"q": q, "type": types, "limit": limit,
                                    "archived": archived})

    def smart_tags_autocomplete(self, linked_type: str, *,
                                autocomplete: Optional[str] = None) -> dict:
        """`GET /smart-tags/{linkedtype}/autocomplete` — existing tags.

        Args:
            linked_type: type of object carrying the tag (`company`,
                `individual`, `contact`, `opportunity`, `invoice`…).
        """
        return self.request("GET",
                            f"smart-tags/{self._resource(linked_type, 'linked_type')}/autocomplete",
                            params={"autocomplete": autocomplete})
