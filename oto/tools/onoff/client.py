"""Onoff Business public API client (https://public-apigateway.onoffapp.net/api/v1) —
business telephony: members and their numbers, departments, call logs and call metadata
(note, tags, transcription, evaluation), call tags, SMS logs and threads, a member's
contacts, and the organization's statistics.

The client of the `onoff` description (`connectors/onoff/connector.yaml`): one method per
function, named like it, with its arguments; answers are returned as parsed JSON.

## Account

One API key per Onoff Business organization, created by an admin in the B2B Console
(Integrations > API keys), sent in the `x-api-key` header. It acts on every member,
number, call, SMS and contact of the organization. The API is offered on the MAX plan.

## Protocol facts that shape a caller

- **Lists page by an opaque offset token**: an answer gives `nextOffset`, sent back as
  `offset`. The SMS lists give it inside each item: pass the last item's.
- **Calls, SMS and contacts are read per member** (`member_id`, from `list_members`).
- **A contact's phone numbers keep Onoff's keys** (`{type, phoneNumber}`), sent as given;
  `update_contact` (PUT) replaces them with those given.
- **No audio, no signed address**: recordings, voicemails and the monthly report are not
  served here (their answer is a pre-signed address).
- **Rate limit: 2 requests per second, bursts of 4** (429 above): a 429 is replayed twice
  at most, after a short wait. Never redirected: the key travels in a custom header,
  which `requests` would forward to another host.
"""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import requests

from ..common import raise_for_upstream
from ..common.credentials import require
from ..common.url_guard import refuse_redirect

_HTTP_TIMEOUT = (10, 30)  # (connect, read): the description's 30 s, never an unbounded wait
BASE_URL = "https://public-apigateway.onoffapp.net"

#: After a 429: two more tries at most, 1 s then 2 s later (Onoff documents no Retry-After).
_RATE_LIMIT_WAITS = (1.0, 2.0)
_sleep = time.sleep

MAX_PAGE = 100
MAX_PHONE_NUMBERS = 20
NUMBER_STATUSES = ("USED", "AVAILABLE")

_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_COUNTRY = re.compile(r"^[A-Z]{2}$")
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_PHONE = re.compile(r"^\+?[0-9 ().-]{3,32}$")
_PHONE_KEYS = frozenset({"type", "phoneNumber"})


class OnoffUnreadable(RuntimeError):
    """Onoff answered a success whose body is not JSON: nothing can be read from it."""


# --- local checks: what the description's schemas refuse, refused before any call ------------


def _ident(value: Any, name: str, *, required: bool = True) -> Optional[str]:
    if value is None and not required:
        return None
    if not isinstance(value, str) or not _ID.match(value):
        raise ValueError(f"`{name}` must be an Onoff id (letters, digits, `-`, `_`); got {value!r}.")
    return value


def _text(value: Any, name: str, *, maximum: int, required: bool = False,
          empty: bool = False) -> Optional[str]:
    if value is None and not required:
        return None
    if not isinstance(value, str) or len(value) > maximum or (not empty and not value):
        raise ValueError(f"`{name}` must be a {'' if empty else 'non-empty '}string of at most "
                         f"{maximum} characters; got {value!r}.")
    return value


def _date(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _DATE.match(value):
        raise ValueError(f"`{name}` must be a date YYYY-MM-DD; got {value!r}.")
    return value


def _limit(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_PAGE:
        raise ValueError(f"`limit` must be between 1 and {MAX_PAGE}; got {value!r}.")
    return value


def _offset(value: Any) -> Optional[str]:
    return _text(value, "offset", maximum=256)


def _pattern(value: Any, name: str, pattern: "re.Pattern[str]", what: str,
             *, required: bool = False) -> Optional[str]:
    if value is None and not required:
        return None
    if not isinstance(value, str) or not pattern.match(value):
        raise ValueError(f"`{name}` must be {what}; got {value!r}.")
    return value


def _flag(value: Any, name: str) -> Optional[bool]:
    if value is None:
        return None
    if not isinstance(value, bool):
        raise ValueError(f"`{name}` must be true or false; got {value!r}.")
    return value


def _phone_numbers(values: Any) -> List[Dict[str, Any]]:
    """Each {phoneNumber, type?}, with Onoff's keys, sent as given."""
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_PHONE_NUMBERS:
        raise ValueError(f"`phone_numbers` must be a list of 1 to {MAX_PHONE_NUMBERS} "
                         "{phoneNumber, type?}.")
    for i, item in enumerate(values):
        where = f"`phone_numbers`[{i}]"
        if not isinstance(item, dict) or "phoneNumber" not in item or set(item) - _PHONE_KEYS:
            raise ValueError(f"{where} must be {{phoneNumber, type?}}; got {item!r}.")
        _pattern(item["phoneNumber"], f"{where}.phoneNumber", _PHONE, "a phone number",
                 required=True)
        if "type" in item:
            _text(item["type"], f"{where}.type", maximum=32, required=True)
    return values


def _a_name(first_name: Any, last_name: Any) -> None:
    if first_name is None and last_name is None:
        raise ValueError("A contact needs `first_name` or `last_name`.")


def _email(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 254 or "@" not in value:
        raise ValueError(f"`email` must be an email address; got {value!r}.")
    return value


def _compact(mapping: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in mapping.items() if v is not None}


def _segment(value: str) -> str:
    return quote(value, safe="")


class OnoffClient:
    """Onoff Business public API on one organization, authenticated by its API key."""

    BASE_URL = BASE_URL

    def __init__(self, api_key: Optional[str] = None):
        """
        Args:
            api_key: the organization's Onoff Business API key, sent as `x-api-key`.
        """
        self.api_key = require(api_key, "ONOFF_API_KEY").strip()
        self.session = requests.Session()
        # The key in the HEADER only — never in the URL, which ends up in exception
        # messages, logs and error tracking.
        self.session.headers.update({"x-api-key": self.api_key, "Accept": "application/json"})

    # --- transport ----------------------------------------------------------

    def _call(self, method: str, path: str, *, query: Optional[Dict[str, Any]] = None,
              body: Optional[Dict[str, Any]] = None) -> Any:
        """One request under the API root, absent values dropped; a 429 replayed twice at
        most. A refusal or a redirect raises `UpstreamHTTPError`, a success that is not JSON
        `OnoffUnreadable`."""
        params = _compact(query or {})
        url = f"{self.BASE_URL}{path}"
        payload = _compact(body) if body is not None else None
        for wait in (*_RATE_LIMIT_WAITS, None):
            resp = self.session.request(method, url, params=params or None, json=payload,
                                        timeout=_HTTP_TIMEOUT, allow_redirects=False)
            if resp.status_code != 429 or wait is None:
                break
            _sleep(wait)
        refuse_redirect(resp, service="onoff")
        raise_for_upstream(resp, service="onoff")
        if not resp.content:
            return {}
        try:
            return resp.json()
        except ValueError:
            raise OnoffUnreadable(
                f"Onoff answered HTTP {resp.status_code} on {method} {path} with a body that "
                f"is not JSON: {(resp.text or '').strip()[:200]!r}") from None

    # --- organization -------------------------------------------------------

    def list_members(self, limit: Optional[int] = None, offset: Optional[str] = None) -> Any:
        """GET /api/v1/members — one page of members; next page: nextOffset as offset."""
        return self._call("GET", "/api/v1/members",
                          query={"limit": _limit(limit), "offset": _offset(offset)})

    def get_member(self, member_id: str) -> Any:
        """GET /api/v1/members/:memberId — one member."""
        return self._call("GET", f"/api/v1/members/{_segment(_ident(member_id, 'member_id'))}")

    def list_numbers(self, status: str, *, member_id: Optional[str] = None,
                     country_code: Optional[str] = None, limit: Optional[int] = None,
                     offset: Optional[str] = None) -> Any:
        """GET /api/v1/numbers — one page of the numbers held (USED) or assignable (AVAILABLE)."""
        if status not in NUMBER_STATUSES:
            raise ValueError(f"`status` must be one of {', '.join(NUMBER_STATUSES)}; got {status!r}.")
        return self._call("GET", "/api/v1/numbers", query={
            "status": status, "memberId": _ident(member_id, "member_id", required=False),
            "countryCode": _pattern(country_code, "country_code", _COUNTRY, "a country code like FR"),
            "limit": _limit(limit), "offset": _offset(offset)})

    def get_number(self, number_id: str) -> Any:
        """GET /api/v1/numbers/:numberId — one phone number."""
        return self._call("GET", f"/api/v1/numbers/{_segment(_ident(number_id, 'number_id'))}")

    def list_departments(self, limit: Optional[int] = None, offset: Optional[str] = None) -> Any:
        """GET /api/v1/departments — one page of departments."""
        return self._call("GET", "/api/v1/departments",
                          query={"limit": _limit(limit), "offset": _offset(offset)})

    # --- calls --------------------------------------------------------------

    def list_calls(self, member_id: str, start_date: str, end_date: str, *,
                   number_id: Optional[str] = None, limit: Optional[int] = None,
                   offset: Optional[str] = None) -> Any:
        """GET /api/v1/calls — one page of a member's call log between two dates."""
        return self._call("GET", "/api/v1/calls", query={
            "memberIdRef": _ident(member_id, "member_id"),
            "startDate": _date(start_date, "start_date"), "endDate": _date(end_date, "end_date"),
            "numberIdRef": _ident(number_id, "number_id", required=False),
            "limit": _limit(limit), "offset": _offset(offset)})

    def get_call(self, call_id: str) -> Any:
        """GET /api/v1/calls/:callId/logs — a call's metadata: note, tags, transcription,
        evaluation, recording and voicemail ids."""
        return self._call("GET", f"/api/v1/calls/{_segment(_ident(call_id, 'call_id'))}/logs")

    def list_call_tags(self) -> Any:
        """GET /api/v1/calls/tags — every call tag of the organization."""
        return self._call("GET", "/api/v1/calls/tags")

    def get_call_tag(self, tag_id: str) -> Any:
        """GET /api/v1/calls/tags/:tagId — one call tag."""
        return self._call("GET", f"/api/v1/calls/tags/{_segment(_ident(tag_id, 'tag_id'))}")

    # --- SMS ----------------------------------------------------------------

    def list_messages(self, member_id: str, start_date: str, end_date: str, *,
                      number_id: Optional[str] = None, limit: Optional[int] = None,
                      offset: Optional[str] = None) -> Any:
        """GET /api/v1/messages — a member's SMS between two dates; next page: the last
        item's nextOffset as offset."""
        return self._call("GET", "/api/v1/messages", query={
            "memberIdRef": _ident(member_id, "member_id"),
            "startDate": _date(start_date, "start_date"), "endDate": _date(end_date, "end_date"),
            "numberIdRef": _ident(number_id, "number_id", required=False),
            "limit": _limit(limit), "offset": _offset(offset)})

    def list_thread_messages(self, thread_id: str, member_id: str, *,
                             limit: Optional[int] = None, offset: Optional[str] = None) -> Any:
        """GET /api/v1/threads/:threadId/messages — the SMS of one conversation."""
        return self._call(
            "GET", f"/api/v1/threads/{_segment(_ident(thread_id, 'thread_id'))}/messages",
            query={"memberIdRef": _ident(member_id, "member_id"), "limit": _limit(limit),
                   "offset": _offset(offset)})

    # --- contacts -----------------------------------------------------------

    def list_contacts(self, member_id: str, *, search: Optional[str] = None,
                      limit: Optional[int] = None, offset: Optional[str] = None) -> Any:
        """GET /api/v1/contacts — one page of a member's contacts, searched by phone or name."""
        return self._call("GET", "/api/v1/contacts", query={
            "memberIdRef": _ident(member_id, "member_id"),
            "search": _text(search, "search", maximum=256),
            "limit": _limit(limit), "offset": _offset(offset)})

    def get_contact(self, contact_id: str, member_id: str) -> Any:
        """GET /api/v1/contacts/:contactId — one contact of a member."""
        return self._call("GET", f"/api/v1/contacts/{_segment(_ident(contact_id, 'contact_id'))}",
                          query={"memberIdRef": _ident(member_id, "member_id")})

    # --- statistics ---------------------------------------------------------

    def get_statistics(self, start_date: str, end_date: str, *,
                       timezone: Optional[str] = None) -> Any:
        """GET /api/v1/statistics — the organization's totals between two dates."""
        return self._call("GET", "/api/v1/statistics", query={
            "startDate": _date(start_date, "start_date"), "endDate": _date(end_date, "end_date"),
            "timezone": _text(timezone, "timezone", maximum=64)})

    # --- acting -------------------------------------------------------------

    @staticmethod
    def _contact_body(member_id, phone_numbers, first_name, last_name, email,
                      company_name, *, company_may_be_empty: bool) -> dict:
        _a_name(first_name, last_name)
        return {
            "memberIdRef": _ident(member_id, "member_id"),
            "firstName": _text(first_name, "first_name", maximum=128),
            "lastName": _text(last_name, "last_name", maximum=128),
            "phoneNumbers": _phone_numbers(phone_numbers), "email": _email(email),
            "companyName": _text(company_name, "company_name", maximum=256,
                                 empty=company_may_be_empty)}

    def create_contact(self, member_id: str, phone_numbers: List[dict], *,
                       first_name: Optional[str] = None, last_name: Optional[str] = None,
                       email: Optional[str] = None, company_name: Optional[str] = None) -> Any:
        """POST /api/v1/contacts — a new contact of a member (a phone number and a name)."""
        return self._call("POST", "/api/v1/contacts", body=self._contact_body(
            member_id, phone_numbers, first_name, last_name, email, company_name,
            company_may_be_empty=False))

    def update_contact(self, contact_id: str, member_id: str, phone_numbers: List[dict], *,
                       first_name: Optional[str] = None, last_name: Optional[str] = None,
                       email: Optional[str] = None, company_name: Optional[str] = None) -> Any:
        """PUT /api/v1/contacts/:contactId — rewrite a contact: its phone numbers become
        those given; company_name left out is kept, empty is cleared."""
        return self._call(
            "PUT", f"/api/v1/contacts/{_segment(_ident(contact_id, 'contact_id'))}",
            body=self._contact_body(member_id, phone_numbers, first_name, last_name, email,
                                    company_name, company_may_be_empty=True))

    def create_call_tag(self, tag_name: str, tag_color: str) -> Any:
        """POST /api/v1/calls/tags — a new call tag (#RRGGBB colour)."""
        return self._call("POST", "/api/v1/calls/tags", body={
            "tagName": _text(tag_name, "tag_name", maximum=64, required=True),
            "tagColor": _pattern(tag_color, "tag_color", _COLOR, "#RRGGBB", required=True)})

    def update_call_tag(self, tag_id: str, tag_name: str, tag_color: str, *,
                        hidden: Optional[bool] = None) -> Any:
        """PUT /api/v1/calls/tags/:tagId — rename, recolour, hide or show a call tag."""
        return self._call("PUT", f"/api/v1/calls/tags/{_segment(_ident(tag_id, 'tag_id'))}", body={
            "tagName": _text(tag_name, "tag_name", maximum=64, required=True),
            "tagColor": _pattern(tag_color, "tag_color", _COLOR, "#RRGGBB", required=True),
            "hidden": _flag(hidden, "hidden")})


__all__ = ["OnoffClient", "OnoffUnreadable", "BASE_URL"]
