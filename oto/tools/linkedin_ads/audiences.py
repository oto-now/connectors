"""LinkedIn Matched Audiences — the WRITES on DMP segments (create, stream members,
delete), on top of the read-only `LinkedInAdsClient`.

Qualification (docs/conception/concevoir-un-connecteur.md, step 1):

- **Who holds the access**: a person, with a Campaign Manager role OTHER than VIEWER on
  the ad account (managing audiences is refused to a VIEWER).
- **Authentication**: the same Bearer token as the reads, minted by a consent that asked
  `auth.AUDIENCE_SCOPES` (`rw_dmp_segments`, a separate LinkedIn product granted per
  application — not part of the Advertising API). A read-only token is refused (403).
- **Engages**: creates and deletes audiences on the account, and sends LinkedIn the
  people or companies of a list. No spend: an audience costs nothing until a campaign
  targets it.
- **Personal data**: an email address NEVER leaves this module in clear. `hash_email`
  lowercases it, strips every whitespace and sends its SHA-256 hex digest (LinkedIn's
  hashing rule); a value already shaped as a SHA-256 hex digest is passed as is. No
  error message here quotes a member's value.
- **Limits**: at most 5,000 elements per batch call (`MAX_BATCH`: a longer list is
  split here, one POST per chunk); per-member rate limits per minute (600 on `/users`,
  300 on `/companies`) and daily ones, 429 beyond — no retry here. Streaming the same
  ADD (or REMOVE) twice is harmless: LinkedIn answers 201 both times. A REMOVE must
  carry the same identifiers as the ADD it undoes. A new segment needs ~5 s before it
  accepts members; LinkedIn builds the matched audience within ~48 h, campaigns need
  300 matched members, and an audience unused for 30 days is archived.

One method = one endpoint. A batch returns a light receipt, never LinkedIn's raw
answer: `{total, succeeded, unconfirmed: [index], failed: [{index, error}]}`, `index`
being the position in the list passed in (elements refused locally — no identifier, bad
country — are in `failed` without having been sent). `succeeded` counts only the elements
LinkedIn answered 2xx for, one by one; an element it accepted without saying so is in
`unconfirmed`, and may be sent again.

Requires: requests
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Callable, Iterable, Optional

from ..common import raise_for_upstream
from ..common.path_segment import path_segment as seg
from ..http.client import refuse_redirect
from .client import (API_BASE, HTTP_TIMEOUT, SERVICE, LinkedInAdsClient,
                     dmp_segment_id, urn)

#: Elements per BATCH_CREATE call (LinkedIn's cap): "up to 5000 users" / "up to 5000
#: companies in a single batch request" — learn.microsoft.com, Matched Audiences,
#: create-and-manage-segment-users / -companies (li-lms-2026-11, checked 22/12/2026).
MAX_BATCH = 5000
SEGMENT_TYPES = ("USER", "COMPANY")
#: LinkedIn's `sourcePlatform` for a streaming segment, by who pushes: an advertiser
#: for its own accounts, an agency for its clients, a platform for many advertisers.
SOURCE_PLATFORMS = ("DIRECT_API", "AGENCY_API", "PARTNER_API")
ACTIONS = ("ADD", "REMOVE")
#: Plain-text fields of a user element and LinkedIn's maximum length for each: a longer
#: value is cut to it (a long job title still helps the match).
USER_TEXT_LIMITS = {"firstName": 35, "lastName": 35, "title": 100, "company": 50}
USER_FIELDS = ("email", *USER_TEXT_LIMITS, "country")
COMPANY_FIELDS = ("companyName", "organizationUrn", "companyWebsiteDomain",
                  "companyEmailDomain", "companyPageUrl")

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_ISO2 = re.compile(r"^[A-Za-z]{2}$")
_ORGANIZATION = re.compile(r"^urn:li:organization:\d{1,20}$")
_ENUM = re.compile(r"^[A-Z_]{1,40}$")


class SegmentNotConfirmed(RuntimeError):
    """LinkedIn accepted the creation of a segment without giving its id: it may exist."""


def hash_email(value: Any) -> str:
    """LinkedIn's `SHA256_EMAIL`: lowercase, every whitespace removed, SHA-256, hex.
    A value that already IS a SHA-256 hex digest (64 hex characters) is returned
    lowercased, not hashed twice. The refusal never quotes the value."""
    if not isinstance(value, str):
        raise ValueError("`email` must be a string (an address or its SHA-256 hex).")
    text = "".join(value.split()).lower()
    if _HEX64.match(text):
        return text
    local, sep, domain = text.rpartition("@")
    if not sep or not local or "." not in domain:
        raise ValueError("`email` is neither an email address nor a SHA-256 hex digest.")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _choice(name: str, value: Any, allowed: tuple) -> str:
    if value not in allowed:
        raise ValueError(f"`{name}` must be one of {', '.join(allowed)}; got {value!r}.")
    return value


def _closed_keys(item: Any, allowed: tuple, what: str) -> dict:
    if not isinstance(item, dict):
        raise ValueError(f"a {what} is an object with keys among {', '.join(allowed)}.")
    if any(k not in allowed for k in item):
        raise ValueError(f"a {what} has an unknown key; accepted: {', '.join(allowed)}.")
    return {k: v for k, v in item.items() if v not in (None, "")}


def user_element(member: Any, action: str) -> dict:
    """One element of `/dmpSegments/{id}/users`. `member` keys (LinkedIn's names):
    `email` (an address, hashed here, or its SHA-256 hex), `firstName`, `lastName`,
    `title`, `company`, `country` (ISO 3166-1 alpha-2). It needs an `email`, or both
    `firstName` and `lastName`."""
    action = _choice("action", action, ACTIONS)
    m = _closed_keys(member, USER_FIELDS, "member")
    element: dict = {"action": action}
    if "email" in m:
        element["userIds"] = [{"idType": "SHA256_EMAIL", "idValue": hash_email(m["email"])}]
    for field, limit in USER_TEXT_LIMITS.items():
        if field in m:
            if not isinstance(m[field], str):
                raise ValueError(f"`{field}` must be a string.")
            text = " ".join(m[field].split())[:limit]
            if text:
                element[field] = text
    if "country" in m:
        if not isinstance(m["country"], str) or not _ISO2.match(m["country"].strip()):
            raise ValueError("`country` must be a two-letter ISO code (e.g. FR).")
        element["country"] = m["country"].strip().upper()
    if "userIds" not in element and not ("firstName" in element and "lastName" in element):
        raise ValueError("a member needs an `email`, or both `firstName` and `lastName`.")
    return element


def company_element(company: Any, action: str) -> dict:
    """One element of `/dmpSegments/{id}/companies`. `company` keys (LinkedIn's names):
    `companyName`, `organizationUrn` (urn:li:organization:<digits>),
    `companyWebsiteDomain`, `companyEmailDomain`, `companyPageUrl` — at least one."""
    action = _choice("action", action, ACTIONS)
    c = _closed_keys(company, COMPANY_FIELDS, "company")
    element: dict = {"action": action}
    for field, value in c.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"`{field}` must be a non-empty string.")
        value = value.strip()
        if field == "organizationUrn" and not _ORGANIZATION.match(value):
            raise ValueError("`organizationUrn` must be urn:li:organization:<digits>.")
        if field in ("companyWebsiteDomain", "companyEmailDomain"):
            value = value.lower()
        element[field] = value
    if len(element) == 1:
        raise ValueError(f"a company needs at least one of {', '.join(COMPANY_FIELDS)}.")
    return element


def _element_status(status: Any) -> Optional[int]:
    """The HTTP status LinkedIn gives one element, None when it gives none."""
    code = status.get("status") if isinstance(status, dict) else None
    return code if isinstance(code, int) and not isinstance(code, bool) else None


class LinkedInAudiencesClient(LinkedInAdsClient):
    """Matched Audiences on the ad accounts the person's token reaches — the reads of
    `LinkedInAdsClient` plus the DMP segment writes. The token must come from a consent
    that asked `auth.AUDIENCE_SCOPES`."""

    def _post(self, path: str, body: dict, *, batch: bool = False) -> Any:
        headers = {"Content-Type": "application/json"}
        if batch:
            headers["X-RestLi-Method"] = "BATCH_CREATE"
        resp = self.session.post(f"{API_BASE}{path}", json=body, headers=headers,
                                 timeout=HTTP_TIMEOUT, allow_redirects=False)
        refuse_redirect(resp)
        raise_for_upstream(resp, service=SERVICE)
        return resp

    def _delete(self, path: str) -> Any:
        resp = self.session.delete(f"{API_BASE}{path}", timeout=HTTP_TIMEOUT,
                                   allow_redirects=False)
        refuse_redirect(resp)
        raise_for_upstream(resp, service=SERVICE)
        return resp

    # --- segments ----------------------------------------------------------------------

    def create_segment(self, account_id: Any, name: str, *, source_platform: str,
                       segment_type: str = "USER", description: Optional[str] = None,
                       source_segment_id: Optional[str] = None) -> dict:
        """An empty streaming segment (USER: people, COMPANY: companies) on one account,
        onboarded to LinkedIn. Returns `{id, account, name, type}` — `id` read from the
        `x-restli-id` header. Wait ~5 s before streaming members into it.

        Raises `SegmentNotConfirmed` when LinkedIn accepts without that header."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("`name` is required.")
        body: dict = {
            "name": name.strip(),
            "account": urn(account_id, "account"),
            "type": _choice("segment_type", segment_type, SEGMENT_TYPES),
            "sourcePlatform": _choice("source_platform", source_platform,
                                      SOURCE_PLATFORMS),
            "destinations": [{"destination": "LINKEDIN"}],
        }
        if description:
            body["description"] = str(description)
        if source_segment_id:
            body["sourceSegmentId"] = str(source_segment_id)
        resp = self._post("/dmpSegments", body)
        headers = getattr(resp, "headers", None) or {}
        new_id = headers.get("x-restli-id") or headers.get("X-RestLi-Id") or ""
        if not new_id:
            raise SegmentNotConfirmed(
                "LinkedIn accepted the creation but gave no id: the audience may exist. "
                "Look for its name with list_segments on this account before creating it again.")
        return {"id": str(new_id), "account": body["account"],
                "name": body["name"], "type": body["type"]}

    def delete_segment(self, segment_id: Any) -> dict:
        """Deletes the segment with its destination and its ad segment. LinkedIn refuses
        (400) while an active campaign uses it."""
        sid = dmp_segment_id(segment_id)
        self._delete(f"/dmpSegments/{seg(sid, 'segment_id')}")
        return {"id": sid, "deleted": True}

    # --- members -----------------------------------------------------------------------

    def _stream(self, path: str, action: str, items: Iterable[Any],
                build: Callable[[Any, str], dict]) -> dict:
        action = _choice("action", action, ACTIONS)
        items = list(items or ())
        failed: list[dict] = []
        unconfirmed: list[int] = []
        ready: list[tuple[int, dict]] = []
        for index, item in enumerate(items):
            try:
                ready.append((index, build(item, action)))
            except ValueError as e:
                failed.append({"index": index, "error": str(e)})
        succeeded = 0
        for start in range(0, len(ready), MAX_BATCH):
            chunk = ready[start:start + MAX_BATCH]
            resp = self._post(path, {"elements": [el for _, el in chunk]}, batch=True)
            try:
                payload = resp.json()
            except ValueError:
                payload = {}
            statuses = payload.get("elements") if isinstance(payload, dict) else None
            if not isinstance(statuses, list) or len(statuses) != len(chunk):
                statuses = [None] * len(chunk)  # no answer can be matched to its element
            for (index, _), status in zip(chunk, statuses):
                code = _element_status(status)
                if code is None:
                    unconfirmed.append(index)
                elif 200 <= code < 300:
                    succeeded += 1
                else:
                    failed.append({"index": index, "error": f"refused by LinkedIn (status {code})"})
        failed.sort(key=lambda f: f["index"])
        return {"total": len(items), "succeeded": succeeded, "unconfirmed": unconfirmed,
                "failed": failed}

    def stream_users(self, segment_id: Any, action: str, members: Iterable[Any]) -> dict:
        """ADD or REMOVE people (`user_element` for a member's keys), split into calls
        of `MAX_BATCH`. Emails leave hashed. → `{total, succeeded, unconfirmed, failed}`.

        A whole-call refusal (401/403/429/5xx, or a 400 on the batch's syntax) raises
        `UpstreamHTTPError`: with more than `MAX_BATCH` entries, the chunks already sent
        stay sent and their receipt is lost. Replaying the whole list is safe (LinkedIn
        answers 201 to a repeated ADD or REMOVE); a caller that needs the receipt sends
        at most `MAX_BATCH` per call."""
        return self._stream(f"/dmpSegments/{seg(dmp_segment_id(segment_id), 'segment_id')}/users", action,
                            members, user_element)

    def stream_companies(self, segment_id: Any, action: str,
                         companies: Iterable[Any]) -> dict:
        """ADD or REMOVE companies (`company_element` for their keys), split into calls
        of `MAX_BATCH`. → `{total, succeeded, unconfirmed, failed}`."""
        return self._stream(f"/dmpSegments/{seg(dmp_segment_id(segment_id), 'segment_id')}/companies",
                            action, companies, company_element)
