"""Member & company profiles, with the #153 anti-mismatch guard.

Extracted from `client.py` (split by domain, frozen public surface). The
member identifier of `get_profile` is normalised here. This mixin is
never instantiated on its own — it is composed into `UnipileClient`, which
provides the transport (`_request`, `_acct`, `_norm`, `_by_shape`, `session`).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional
from urllib.parse import unquote

from ..const import _SCRAPE_TIMEOUT, _sections_param, _slug_from_company_url
from ..errors import UnipileError
from ..open_addresses import without_open_addresses
from ...common.path_segment import path_segment as seg


# A member profile address: `[https://][xx.|www.]linkedin.com/in/<slug>[/…][?…][#…]`.
# The `variant` of a member profile, as the Unipile v2 reference lists them.
PROFILE_VARIANTS = ("linkedin_classic", "linkedin_recruiter", "linkedin_sales_navigator")
_MEMBER_URL = re.compile(
    r"^(?:https?://)?(?:[a-z0-9-]+\.)*linkedin\.com/in/([^/?#]+)", re.IGNORECASE)
_ESCAPE = re.compile(r"%[0-9A-F]{2}")


def _member_slug(identifier: str) -> str:
    """The identifier as given, or the slug of a `linkedin.com/in/<slug>` address
    (scheme, subdomain, trailing segments, query and fragment dropped)."""
    ident = str(identifier).strip()
    m = _MEMBER_URL.match(ident)
    return m.group(1) if m else ident.rstrip("/")


def _member_path_segment(identifier: str) -> str:
    """Path segment of `/users/{…}` for a member identifier.

    The slug of a profile address, percent-encoded (`n%c3%a9e`) or not (`née`),
    and the address itself, all give the same segment. A slug with a non-ASCII
    character is sent in the percent-encoded form of the profile address
    (UTF-8, NFC, lowercase hex), itself escaped as a path segment: `née` →
    `n%25c3%25a9e`. Any other identifier (ASCII slug, provider id, URN) is
    escaped once, as before."""
    raw = _member_slug(identifier)
    slug = unicodedata.normalize("NFC", unquote(raw))
    if slug.isascii():
        return seg(slug, "identifier")
    in_address = _ESCAPE.sub(lambda m: m.group(0).lower(), seg(slug, "identifier", safe=""))
    return seg(in_address, "identifier", slashes="refused")


# A member id rather than a slug: a provider id (`ACoA…`, `AE…`) or a numeric id. Slugs are
# lowercase; these carry capitals after their prefix, or are digits only.
_MEMBER_ID = re.compile(r"(ACo|AE)[A-Za-z0-9_-]*[A-Z][A-Za-z0-9_-]*|[0-9]+")


def _id_format(identifier: str) -> str:
    """The family of a member id, to compare like with like: provider id (`ACoA…`), product id
    (`AE…`), numeric — or "" for anything else (a slug)."""
    if not _MEMBER_ID.fullmatch(identifier):
        return ""
    return "num" if identifier.isdigit() else identifier[:3].lower() if identifier.startswith(
        "ACo") else "ae"


def _comparable(identifier: Any) -> str:
    """Identifier reduced for the identity guard: slug of an address, percent
    escapes decoded, Unicode NFC, case-folded, no trailing slash."""
    slug = _member_slug(str(identifier or ""))
    return unicodedata.normalize("NFC", unquote(slug)).strip().rstrip("/").casefold()


def _without_accents(identifier: str) -> str:
    """A comparable identifier without its diacritics (`née` → `nee`)."""
    return "".join(c for c in unicodedata.normalize("NFKD", identifier)
                   if not unicodedata.combining(c))


# Said in the answer when none of its ids is the one requested.
UNVERIFIED_IDENTITY = (
    "The answer names this member by none of the ids requested: it may be someone else. Check the name and "
    "the current job with the person who asks before relying on it, and never send a message on its word alone.")


def _ids_of(resp: dict) -> list[str]:
    """The ids by which an answer names its member or its company, "" for each one absent."""
    specifics = resp.get("specifics") if isinstance(resp.get("specifics"), dict) else {}
    return [str(resp.get(k) or "") for k in ("public_identifier", "id", "provider_id", "member_urn")] + [
        str(specifics.get("member_id") or "")]


def _names(requested: str, resp: dict) -> bool:
    """True if one of the ids of `resp` is the one requested, in any of its forms."""
    req = _comparable(requested)
    cands = {_comparable(c) for c in _ids_of(resp)} - {""}
    return req in cands or _without_accents(req) in {_without_accents(c) for c in cands}


class _ProfilesMixin:
    """Member & company profiles, with the #153 anti-mismatch guard."""

    @staticmethod
    def _identity_ok(requested: str, resp: dict, expect_object: str,
                     ids_may_differ: bool = False) -> bool:
        """True if `resp` matches both the requested type AND identifier.
        Tolerates slug↔id (compares requested to `public_identifier`, `id`,
        `provider_id`, `member_urn`, `specifics.member_id` — a product's view, Recruiter's, may answer
        another `id` for the same member), and the forms of one slug: a profile
        address, percent-encoded or not, any case (see `_comparable`),
        with or without its accents (a slug read under its accent-free form).
        `ids_may_differ`: the answer may name the member by ids of another family than the one
        requested (a product's view of a profile requested by id). One of its ids equal to the
        request: accepted. An id of the SAME family as the request that differs: another member,
        rejected. No id of that family: only the type can be checked."""
        if not isinstance(resp, dict):
            return False
        obj = resp.get("object")
        if obj and expect_object and obj != expect_object:
            return False  # e.g. requested UserProfile, received CompanyProfile (#148/#149)
        raw = _ids_of(resp)
        if not any(_comparable(c) for c in raw):
            return True  # no id to compare → let it through
        if _names(requested, resp):
            return True
        if not ids_may_differ:
            return False
        famille = _id_format(_member_slug(requested).strip())
        return bool(famille) and not any(_id_format(c.strip()) == famille for c in raw if c)

    def get_profile(self, identifier: str, sections: str = "*",
                    variant: Optional[str] = None) -> dict:
        """Full profile. `identifier` = public identifier (slug, percent-encoded
        or not), profile address (`https://www.linkedin.com/in/<slug>/`) or
        provider id — see `_member_path_segment`. `variant` = the product the profile is
        read through (`linkedin_classic`, `linkedin_recruiter`, `linkedin_sales_navigator`);
        Unipile's default otherwise.

        #153 guard: rejects a response that doesn't match the requested member
        (wrong pairing observed under concurrency) → retryable `UnipileError`.

        An answer with no id to compare with the one requested is served with
        `identity_verified: False` and `identity_note`: nothing in it proves it is the
        requested member, so nobody is written to on its word. Neither key otherwise."""
        params: dict[str, Any] = {}
        secs = _sections_param(sections)
        if secs:
            params["with_sections"] = secs
        if variant:
            if variant not in PROFILE_VARIANTS:
                raise UnipileError(
                    f"get_profile: variant must be one of {', '.join(PROFILE_VARIANTS)}.")
            params["variant"] = variant
        data = self._request(
            "GET", self._acct(f"/users/{_member_path_segment(identifier)}"), params=params
        )
        # Read through a product (Recruiter, Sales Navigator) and requested by id, the answer may
        # carry that product's id for the member, in a format the reference does not document:
        # requested by id, the type alone is checked; requested by slug, the slug still is.
        by_id = bool(variant) and variant != "linkedin_classic" and bool(
            _MEMBER_ID.fullmatch(_member_slug(identifier).strip()))
        if not self._identity_ok(identifier, data, "UserProfile", ids_may_differ=by_id):
            got = (data or {}).get("public_identifier") or (data or {}).get("id")
            raise UnipileError(
                f"Unipile identity_mismatch: requested profile {identifier!r}, "
                f"received {got!r} (object={(data or {}).get('object')!r}). "
                "Response rejected — retry."
            )
        profile = without_open_addresses("get_profile", data)
        if isinstance(profile, dict) and not _names(identifier, data):
            profile = {**profile, "identity_verified": False, "identity_note": UNVERIFIED_IDENTITY}
        return profile

    def _get_company_raw(self, identifier: str) -> dict:
        """Raw company GET + #153 anti-mismatch guard. Raises as is
        (404 included) — the resolution fallback lives in `get_company`."""
        data = self._request(
            "GET", self._acct(f"/linkedin/company/{seg(identifier, 'identifier', slashes='refused')}"),
            timeout=_SCRAPE_TIMEOUT,
        )
        if not self._identity_ok(identifier, data, "CompanyProfile"):
            got = (data or {}).get("public_identifier") or (data or {}).get("id")
            raise UnipileError(
                f"Unipile identity_mismatch: requested company {identifier!r}, "
                f"received {got!r} (object={(data or {}).get('object')!r}). "
                "Response rejected — retry."
            )
        return without_open_addresses("get_company", data)

    def _resolve_company_slugs(self, name: str, limit: int = 5) -> list[str]:
        """#176: search companies by name → candidate `public_identifier`s,
        in order of relevance. Best-effort: must never mask the original
        404 (any search error → no candidates)."""
        try:
            res = self.search(category="companies", keywords=name)
        except Exception:  # noqa: BLE001 — best-effort resolution, never fatal
            return []
        items = (res or {}).get("items") or (res or {}).get("data") or []
        out: list[str] = []
        for it in items[:limit]:
            if not isinstance(it, dict):
                continue
            slug = it.get("public_identifier") or _slug_from_company_url(
                it.get("public_profile_url") or it.get("profile_url") or ""
            )
            if slug:
                out.append(slug)
        return list(dict.fromkeys(out))  # dedup preserving order

    def get_company(self, identifier: str, resolve: bool = True) -> dict:
        """Company page. `identifier` = slug (`public_identifier`) or numeric id.

        #153 guard: rejects a response for another object/identifier.
        Tolerant resolution #176: if the provided slug is not found (404) and
        is not numeric, we try a company search by name to find the canonical
        `public_identifier` (e.g. `mooniz` → `mooniz1`) and retry.
        On failure → clean 404 enriched with close candidates (`resolve=False` turns
        off the fallback)."""
        try:
            return self._get_company_raw(identifier)
        except UnipileError as e:
            ident = str(identifier).strip()
            if not resolve or e.status_code != 404 or ident.isdigit():
                raise
            candidates = self._resolve_company_slugs(ident)
            for slug in candidates:
                if slug.strip().lower() != ident.lower():
                    try:
                        return self._get_company_raw(slug)
                    except UnipileError:
                        continue
            if candidates:
                raise UnipileError(
                    f"Unipile 404: company {identifier!r} not found. "
                    f"Close candidate slugs: {', '.join(candidates)}.",
                    status_code=404,
                ) from e
            raise
