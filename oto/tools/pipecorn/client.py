"""Pipecorn API client — waterfall contact enrichment (professional email, mobile phone),
a person's profile, a company's firmographics, technologies and job postings, and the
account's credit balance.

Authenticated by an API key in **`X-API-KEY`** (Pipecorn → Settings → API keys). A
test key (`pc_test_…`, and the public `pc_test_demo`) answers every route with sample
data and spends nothing; responses carry `Pipecorn-Mode: test`. One method = one
endpoint; responses are returned as-is.

What the caller needs to know, and cannot guess:

- **Two hosts, two ways.** The SYNCHRONOUS enrichment (`enrich_contact`) is served on
  `https://api.pipecorn.com/v2` only. The same path on the main host
  (`https://app.pipecorn.com/api/v2`) is the ASYNCHRONOUS one (`submit_enrichment`):
  it answers `200` with `status: "pending"` and an `enrichment_id`, and the result is
  read later on `GET /contacts/{id}` (`get_enrichment`). Every other route (credits,
  account) lives on the main host. Hence `SYNC_URL` and `BASE_URL`, never swapped.
  The description (`connectors/pipecorn/connector.yaml`) covers the main host only;
  `enrich_contact`, on the other host, stays the client's.
- **What a lookup needs.** `phone` needs `linkedin_url`; `email`
  takes `linkedin_url`, or `firstname` + `lastname` + `domain` or `company_name`.
  Checked here before the call (Pipecorn answers 422, before any credit is spent).
- **What it costs** (Pipecorn credits, per result FOUND, nothing on a miss): 3 per
  professional email, 30 per phone — and a phone only bills
  when a MOBILE (`mobile` or `fixed_or_mobile`) is found, written with a `+` or not.
  The response carries no cost field: `credits_spent` derives it from what the answer
  holds.
- **Profiles, accounts, technologies, jobs** (main host, SYNCHRONOUS; `LOOKUP_CREDITS`):
  a person 1 credit and a company 1 credit when resolved, nothing on a miss; a
  technology stack 3 credits per request; job postings 1 credit per job returned
  (`limit`, at most 100, bounds it). Each takes `timeout`, like `enrich_contact`: a
  caller with a tighter budget bounds its wait (a lookup cut off may still be billed).
- **A third party's personal email is refused**, whatever the key, before any call
  (`PERSONAL_EMAIL_REFUSED`): Pipecorn's `personal_email` is never asked. The
  synchronous lookups are priced for no contact: their answers are returned as-is, and
  `without_contacts` removes every email and phone field from them, at any depth (a
  hiring team's members included) — what a consumer serves goes through it.
- **People searches** (main host, `_api/search.py`): the people at one company (a
  search, created then read back with `get_search`) and a preview by filters, both on
  Pipecorn's people DATABASE (`live: false`, always). No credit: a search draws on the
  plan's extraction limits; the preview draws on nothing. A lead carries contact fields:
  serve it through `without_contacts`.
- **Company searches** (main host, `_api/companies.py`): an import of the companies
  matching filters (read back with `get_list`; Pipecorn also requires a `webhook_url`)
  and a preview, on its companies DATABASE. No credit: the company import limits.
- **The account's searches, lists and personas** (main host, `_api/searches.py`,
  `_api/lists.py`, `_api/personas.py`): their indexes (free), the status of a search's
  leads, deleting a search, creating a company list or appending to one (database
  only, `live: false`), creating, updating and deleting a persona. No credit.
  `advanced_search` (`_api/search.py`) creates a people search by the full set of
  database filters (or a persona), read back with `get_search`.
- **An unreadable answer** (a 2xx whose body is not JSON) raises `PipecornUnreadable`,
  never a `ValueError` that would read as a refused input or key.
- **Credit errors.** 402 `insufficient_credits` (balance too low, nothing spent), 403
  `workspace_limit_exceeded` (the member's weekly cap). Credit-spending routes are
  exempt from rate limits.

Requires: requests
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

import requests

from ..common import raise_for_upstream
from ..common.credentials import require
from ..common.path_segment import path_segment as seg
from ..http.client import refuse_redirect
from ._api.companies import CompaniesMixin
from ._api.lists import ListsMixin
from ._api.personas import PersonasMixin
from ._api.search import SearchMixin
from ._api.searches import SearchesMixin

BASE_URL = "https://app.pipecorn.com/api/v2"
SYNC_URL = "https://api.pipecorn.com/v2"

# (connect, read). Pipecorn runs its own provider waterfall during the sync call;
# a caller with a tighter budget passes its own `timeout`.
HTTP_TIMEOUT = (10, 60)

ENRICHMENT_TYPES = ("email", "phone")
PHONE_TYPES = ("all", "mobile")
#: Pipecorn credits per result found (its published grid, docs "Credits vs limits").
CREDITS = {"email": 3, "phone": 30}
#: Line types a phone is billed on — and that `phone_type=["mobile"]` keeps.
MOBILE_TYPES = frozenset({"mobile", "fixed_or_mobile"})
#: Pipecorn credits of a synchronous lookup (the same grid): `enrich_person` and
#: `enrich_account` when resolved, `company_stack` per request, `company_hiring` per job
#: returned.
LOOKUP_CREDITS = {"enrich_person": 1, "enrich_account": 1, "company_stack": 3,
                  "company_hiring": 1}
#: The look-back windows the job postings accept, in days.
HIRING_WINDOWS = (7, 30, 60, 90, 180)
#: Why Pipecorn's `personal_email` is refused before any call, on any key.
PERSONAL_EMAIL_REFUSED = (
    "A third party's personal email is never looked up: `personal_email` is refused on "
    "every key. Ask for `email` (professional) or `phone`.")

_COUNTRY = re.compile(r"^[A-Z]{2}$")
# A number: six digits at least, written with a `+` or not. What the workspace
# suppressed (`"Contacts not shared"`) has none.
_DIGIT = re.compile(r"\d")
# An enrichment id lands in the path: a UUID, so that no value can reshape the URL.
_ENRICHMENT_ID = re.compile(r"^[0-9a-fA-F-]{36}$")


# A contact field, by its name: what the synchronous lookups are not priced for.
_CONTACT = re.compile(r"e-?mail|phone", re.I)


class PipecornUnreadable(RuntimeError):
    """Pipecorn answered a success whose body is not JSON: nothing can be read from it.
    Not a refused key nor a refused input — the answer itself is unreadable."""


def found_kinds(result: Any, asked: Optional[Iterable[str]] = None) -> Dict[str, bool]:
    """What one finished enrichment found, kind by kind (`email`, `phone`), among the kinds `asked` (the call's `enrichment_type`; all of them when
    None): a field the call did not ask for is never counted, whatever the answer holds.
    A phone is found when a MOBILE (`mobile`, `fixed_or_mobile`) number is listed,
    with or without its `+`; a number the workspace suppressed (`"Contacts not
    shared"`) is not one."""
    kinds = set(ENRICHMENT_TYPES if asked is None else asked)
    if not isinstance(result, dict):
        return {k: False for k in ENRICHMENT_TYPES if k in kinds}
    details = result.get("phone_details") or []
    mobile = any(isinstance(d, dict) and d.get("type") in MOBILE_TYPES
                 and len(_DIGIT.findall(str(d.get("number") or ""))) >= 6
                 for d in details)
    found = {"email": bool(result.get("email")), "phone": mobile}
    return {k: v for k, v in found.items() if k in kinds}


def credits_spent(result: Any, asked: Optional[Iterable[str]] = None) -> int:
    """The Pipecorn credits one finished enrichment cost (the synchronous answer, or
    the `finished` result of an asynchronous one): 3 for an email, 30 when a mobile
    is among the phones; 0 on a miss — what `found_kinds`
    found, at Pipecorn's grid (`CREDITS`)."""
    return sum(CREDITS[k] for k, hit in found_kinds(result, asked).items() if hit)


def without_contacts(answer: Any) -> Any:
    """`answer` without any email or phone field, at any depth (a key naming `email` or
    `phone`, whatever its case: `personal_email`, `emails`, `mobile_phone`…). Applied to
    the answers of the synchronous lookups (profile, account, technologies, jobs): none
    is priced for a contact, and a third party's personal email is never served."""
    if isinstance(answer, dict):
        return {k: without_contacts(v) for k, v in answer.items()
                if not (isinstance(k, str) and _CONTACT.search(k))}
    if isinstance(answer, list):
        return [without_contacts(v) for v in answer]
    return answer


class PipecornClient(SearchMixin, CompaniesMixin, SearchesMixin, ListsMixin, PersonasMixin):
    """Pipecorn API v2: waterfall enrichment (synchronous, or submitted then polled),
    profiles, accounts, technologies and job postings, people and company searches in its
    database (`_api/search.py`, `_api/companies.py`), the account's searches, company lists and
    personas (`_api/searches.py`, `_api/lists.py`, `_api/personas.py`), and the account's balance."""

    BASE_URL = BASE_URL
    SYNC_URL = SYNC_URL

    def __init__(self, api_key: Optional[str] = None):
        """
        Args:
            api_key: Pipecorn API key (Settings → API keys), sent as `X-API-KEY`.
        """
        self.api_key = require(api_key, "PIPECORN_API_KEY").strip()
        self.session = requests.Session()
        self.session.headers.update({"X-API-KEY": self.api_key,
                                     "Accept": "application/json"})

    # --- transport ----------------------------------------------------------

    def _call(self, method: str, url: str, *, json: Optional[dict] = None,
              headers: Optional[dict] = None, timeout=HTTP_TIMEOUT) -> Any:
        """One request, never retried (an enrichment spends credits) and never
        redirected (the key is in a custom header, which `requests` would forward).
        A success whose body is not JSON raises `PipecornUnreadable`."""
        resp = self.session.request(method, url, json=json, headers=headers,
                                    timeout=timeout, allow_redirects=False)
        refuse_redirect(resp)
        raise_for_upstream(resp, service="pipecorn")
        if not resp.content:
            return {}
        try:
            return resp.json()
        except ValueError:
            raise PipecornUnreadable(
                f"Pipecorn answered HTTP {resp.status_code} on {method} {url} with a body "
                f"that is not JSON (unreadable answer): {(resp.text or '').strip()[:200]!r}")

    # --- account ------------------------------------------------------------

    def probe(self) -> Any:
        """Check that the key authenticates: reads the balance, free."""
        return self.get_credits()

    def get_credits(self) -> Dict[str, Any]:
        """`GET /credits` — `credits.enrichment` is the spendable balance; the other
        `credits.*` are the plan's remaining extraction quotas, `limits.*` their
        ceilings. Free."""
        return self._call("GET", f"{self.BASE_URL}/credits")

    def get_account_info(self) -> Dict[str, Any]:
        """`GET /account` — the plan, the email behind the key, and whether the
        LinkedIn / Sales Navigator sessions are valid. Free."""
        return self._call("GET", f"{self.BASE_URL}/account")

    # --- enrichment ---------------------------------------------------------

    def enrich_contact(self, enrichment_type: List[str], *,
                       linkedin_url: Optional[str] = None,
                       firstname: Optional[str] = None,
                       lastname: Optional[str] = None,
                       domain: Optional[str] = None,
                       company_name: Optional[str] = None,
                       phone_type: Optional[str] = None,
                       phone_country_codes: Optional[List[str]] = None,
                       custom: Optional[Dict[str, Any]] = None,
                       idempotency_key: Optional[str] = None,
                       timeout=HTTP_TIMEOUT) -> Dict[str, Any]:
        """`POST https://api.pipecorn.com/v2/contacts/single_enrich` — synchronous
        waterfall enrichment of ONE contact; the answer holds the result.

        Args:
            enrichment_type: any of `email`, `phone` (Pipecorn's `personal_email` is
                refused, `PERSONAL_EMAIL_REFUSED`).
            linkedin_url: the profile URL — required for `phone`, and enough on its
                own for `email`.
            firstname, lastname, domain, company_name: for `email` without a
                LinkedIn URL (both names, and a domain or a company name).
            phone_type: `all` (default) or `mobile` — with `mobile`, Pipecorn keeps
                looking until a provider has a mobile, and drops landlines.
            phone_country_codes: ISO alpha-2 codes (`FR`, `US`) to keep phones to.
            custom: passed through and returned under `custom`.
            idempotency_key: a retry with the same key and body returns the stored
                answer instead of spending again (kept 24 h).
            timeout: `(connect, read)` seconds, or one number.

        Returns: `{enrichment_id, first_name, last_name, linkedin_profile_url,
        status: "finished", email, email_status, phones, phone_details: [{number,
        type}], phone_status, custom}` —
        only the fields of the asked types. A miss is a 200 with empty fields
        (`phone_status: "not_found"`); `credits_spent` reads what it cost.
        A phone comes back as Pipecorn writes it, with its `+` or not: no country is
        guessed for it.
        """
        body = self._body(enrichment_type, linkedin_url, firstname, lastname, domain,
                          company_name, phone_type, phone_country_codes, custom)
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return self._call("POST", f"{self.SYNC_URL}/contacts/single_enrich", json=body,
                          headers=headers, timeout=timeout)

    def submit_enrichment(self, enrichment_type: List[str], *,
                          linkedin_url: Optional[str] = None,
                          firstname: Optional[str] = None,
                          lastname: Optional[str] = None,
                          domain: Optional[str] = None,
                          company_name: Optional[str] = None,
                          phone_type: Optional[str] = None,
                          phone_country_codes: Optional[List[str]] = None,
                          custom: Optional[Dict[str, Any]] = None,
                          idempotency_key: Optional[str] = None) -> Dict[str, Any]:
        """`POST https://app.pipecorn.com/api/v2/contacts/single_enrich` — ASYNCHRONOUS
        waterfall enrichment of ONE contact: queued, answered at once; the result is
        read later with `get_enrichment`. Same arguments as `enrich_contact`; no
        webhook (the result is polled). Credits are checked before queuing (402 / 403,
        nothing queued) and spent when the enrichment finishes, on what it found.

        Returns: `{enrichment_id, first_name, last_name, status: "pending",
        status_url}`.
        """
        body = self._body(enrichment_type, linkedin_url, firstname, lastname, domain,
                          company_name, phone_type, phone_country_codes, custom)
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return self._call("POST", f"{self.BASE_URL}/contacts/single_enrich", json=body,
                          headers=headers)

    def get_enrichment(self, enrichment_id: str) -> Dict[str, Any]:
        """`GET /contacts/{enrichment_id}` — the result of an asynchronous enrichment.
        Free, and exempt from the rate limit (poll it, backing off from 2 s to 30 s).

        Returns: `status` `pending` (still running), `finished` (every asked type done,
        found or not: `email`, `email_status`, `phone` — a list here, not `phones` —,
        `phone_details`, …) or `failed` (credits ran out while it
        ran: `code` is `insufficient_credits` or `workspace_limit_exceeded`).
        """
        ident = enrichment_id.strip() if isinstance(enrichment_id, str) else ""
        if not _ENRICHMENT_ID.match(ident):
            raise ValueError("`enrichment_id` must be the id an enrichment returned "
                             "(a UUID).")
        return self._call("GET", f"{self.BASE_URL}/contacts/{seg(ident, 'enrichment_id')}")

    # --- profiles, accounts, technologies, jobs (synchronous, main host) -------

    def enrich_person(self, *, linkedin_url: Optional[str] = None,
                      first_name: Optional[str] = None, last_name: Optional[str] = None,
                      company_name: Optional[str] = None,
                      timeout=HTTP_TIMEOUT) -> Dict[str, Any]:
        """`POST /leads/single_enrich` — one person's profile from Pipecorn's database
        (title, current and past positions with each company's domain, headline,
        location, tenure). By `linkedin_url`, or `first_name` + `last_name` +
        `company_name`. No email or phone is priced here (that is the enrichment):
        serve the answer through `without_contacts`. 1 credit when a person is
        resolved, nothing on a miss."""
        if linkedin_url:
            body: Dict[str, Any] = {"linkedin_url": linkedin_url.strip()}
        elif first_name and last_name and company_name:
            body = {"first_name": first_name.strip(), "last_name": last_name.strip(),
                    "company_name": company_name.strip()}
        else:
            raise ValueError("A person needs `linkedin_url`, or `first_name`, `last_name` "
                             "and `company_name`.")
        return self._call("POST", f"{self.BASE_URL}/leads/single_enrich", json=body,
                          timeout=timeout)

    def enrich_account(self, *, domain: Optional[str] = None, name: Optional[str] = None,
                       linkedin_url: Optional[str] = None,
                       country_code: Optional[str] = None,
                       timeout=HTTP_TIMEOUT) -> Dict[str, Any]:
        """`POST /accounts/single_enrich` — one company's firmographics from Pipecorn's
        database (industry, headcount and its growth, department headcount, revenue
        range, headquarters, funding, web traffic). By `domain`, `name` and/or the
        company's `linkedin_url` (the more, the closer the match); `country_code` (ISO
        alpha-2) narrows a name. 1 credit when a company is resolved, nothing on a
        miss."""
        body = self._company(domain, name, linkedin_url,
                             keys=("domain", "name", "company_linkedin_url"))
        if country_code is not None:
            code = str(country_code).strip().upper()
            if not _COUNTRY.match(code):
                raise ValueError("`country_code` must be ISO alpha-2 (FR, US…); got "
                                 f"{country_code!r}.")
            body["country_code"] = code
        return self._call("POST", f"{self.BASE_URL}/accounts/single_enrich", json=body,
                          timeout=timeout)

    def company_stack(self, *, domain: Optional[str] = None, name: Optional[str] = None,
                      linkedin_url: Optional[str] = None,
                      timeout=HTTP_TIMEOUT) -> Dict[str, Any]:
        """`POST /accounts/company_stack` — the technologies a company uses:
        `technologies` (names) and `technologies_with_confidence` [{name, confidence}].
        3 credits per request."""
        body = self._company(domain, name, linkedin_url)
        return self._call("POST", f"{self.BASE_URL}/accounts/company_stack", json=body,
                          timeout=timeout)

    def company_hiring(self, *, domain: Optional[str] = None, name: Optional[str] = None,
                       linkedin_url: Optional[str] = None,
                       posted_within_days: Optional[int] = None,
                       limit: Optional[int] = None,
                       full_description: Optional[bool] = None,
                       job_title_keywords: Optional[List[str]] = None,
                       excluded_job_title_keywords: Optional[List[str]] = None,
                       job_country_codes: Optional[List[str]] = None,
                       timeout=HTTP_TIMEOUT) -> Dict[str, Any]:
        """`POST /accounts/company_hiring` — a company's open job postings: `total_jobs`,
        `truncated`, `company`, `jobs` [{job_title, job_url, job_location,
        employment_statuses, date_posted, description, hiring_team}]. 1 credit PER JOB
        returned (`limit`, at most 100, bounds it); none found, nothing spent.
        `posted_within_days`: 7, 30 (default), 60, 90 or 180. The hiring team names
        people: serve the answer through `without_contacts`."""
        body = self._company(domain, name, linkedin_url)
        if posted_within_days is not None:
            if posted_within_days not in HIRING_WINDOWS:
                raise ValueError("`posted_within_days` must be one of "
                                 f"{', '.join(map(str, HIRING_WINDOWS))}; got "
                                 f"{posted_within_days!r}.")
            body["posted_within_days"] = posted_within_days
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
                raise ValueError(f"`limit` must be an integer from 1 to 100; got {limit!r}.")
            body["limit"] = limit
        if full_description is not None:
            body["full_description"] = bool(full_description)
        for name_, values in (("job_title_keywords", job_title_keywords),
                              ("excluded_job_title_keywords", excluded_job_title_keywords)):
            if values is not None:
                if isinstance(values, str) or not isinstance(values, (list, tuple)) \
                        or not all(isinstance(v, str) and v.strip() for v in values):
                    raise ValueError(f"`{name_}` must be a list of texts.")
                body[name_] = [v.strip() for v in values]
        if job_country_codes is not None:
            codes = [str(c).strip().upper() for c in job_country_codes]
            if not codes or not all(_COUNTRY.match(c) for c in codes):
                raise ValueError("`job_country_codes` must be a non-empty list of ISO "
                                 "alpha-2 codes.")
            body["job_country_codes"] = codes
        return self._call("POST", f"{self.BASE_URL}/accounts/company_hiring", json=body,
                          timeout=timeout)

    @staticmethod
    def _company(domain, name, linkedin_url,
                 keys=("company_domain", "company_name", "company_linkedin_url")
                 ) -> Dict[str, Any]:
        """A company by any of domain, name, LinkedIn page — at least one."""
        body = {k: v.strip() for k, v in zip(keys, (domain, name, linkedin_url))
                if isinstance(v, str) and v.strip()}
        if not body:
            raise ValueError("A company needs `domain`, `name` or `linkedin_url`.")
        return body

    def _body(self, enrichment_type, linkedin_url, firstname, lastname, domain,
              company_name, phone_type, phone_country_codes, custom) -> Dict[str, Any]:
        """The enrichment body, checked: what Pipecorn would refuse with a 422 is
        refused here, before any call."""
        kinds = self._kinds(enrichment_type)
        if "phone" in kinds and not linkedin_url:
            raise ValueError("`linkedin_url` is required for a phone.")
        if "email" in kinds and not linkedin_url:
            if not (firstname and lastname):
                raise ValueError("An email without `linkedin_url` needs `firstname` and "
                                 "`lastname`.")
            if not (domain or company_name):
                raise ValueError("An email without `linkedin_url` needs `domain` or "
                                 "`company_name`.")
        body: Dict[str, Any] = {"enrichment_type": kinds}
        for name, value in (("linkedin_url", linkedin_url), ("firstname", firstname),
                            ("lastname", lastname), ("domain", domain),
                            ("company_name", company_name)):
            if value:
                body[name] = value.strip()
        if phone_type is not None:
            if phone_type not in PHONE_TYPES:
                raise ValueError(f"`phone_type` must be one of {', '.join(PHONE_TYPES)}; "
                                 f"got {phone_type!r}.")
            body["phone_type"] = [phone_type]
        if phone_country_codes is not None:
            codes = [str(c).strip().upper() for c in phone_country_codes]
            if not codes or not all(_COUNTRY.match(c) for c in codes):
                raise ValueError("`phone_country_codes` must be a non-empty list of ISO "
                                 "alpha-2 codes (FR, US…).")
            body["phone_country_codes"] = codes
        if custom is not None:
            if not isinstance(custom, dict):
                raise ValueError("`custom` must be an object.")
            body["custom"] = custom
        return body

    @staticmethod
    def _kinds(enrichment_type: Any) -> List[str]:
        if isinstance(enrichment_type, str):
            enrichment_type = [enrichment_type]
        if not isinstance(enrichment_type, (list, tuple)) or not enrichment_type:
            raise ValueError("`enrichment_type` must be a non-empty list of "
                             f"{', '.join(ENRICHMENT_TYPES)}.")
        kinds = list(dict.fromkeys(enrichment_type))
        if "personal_email" in kinds:
            raise ValueError(PERSONAL_EMAIL_REFUSED)
        unknown = [k for k in kinds if k not in ENRICHMENT_TYPES]
        if unknown:
            raise ValueError(f"Unknown `enrichment_type` {unknown}: accepted "
                             f"{', '.join(ENRICHMENT_TYPES)}.")
        return kinds
