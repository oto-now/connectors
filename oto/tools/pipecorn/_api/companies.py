"""Company searches in Pipecorn's own companies database: a search by filters (an import, read back
later), and a free preview.

Both run on Pipecorn's DATABASE (`live: false`), never on a LinkedIn or Sales Navigator session: the
client always sends `live: false`, and exposes no way to change it.

- **`search_companies`** (`POST /accounts/search`) starts an import of the companies matching the filters
  and answers `201` at once with its `id`, the `total` matching and a short `preview`. Pipecorn EXIGES a
  `webhook_url` (its schema's only required key) and POSTs the result there; the same companies are read
  back with `get_list` and that `id`, which needs no webhook. No credit: it draws on the plan's company
  import limits. At most `COMPANY_LIMIT_MAX` companies per search (Pipecorn caps there).
- **`get_list`** (`GET /lists/{id}`) reads it: `status` (`ONGOING` while it runs, `FINISHED`, or an
  error status), then `companies` [{company_name, company_website, domain, linkedin_url, linkedin_id,
  industry, location, employee_count, employee_range, company_type, year_founded, description}], whole —
  no pagination. Free, not rate-limited.
- **`preview_companies`** (`POST /accounts/search/preview`) counts the companies matching the filters
  (`total_count`) and returns up to 25 of them, without an import. Free: no credit, no plan limit.

`naf_codes` are French NAF rev. 2 codes, sent as Pipecorn's `industry_codes` with `system: naf_rev2`.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ...common.path_segment import path_segment as seg
from .search import _texts

#: Pipecorn's company size bands.
COMPANY_SIZES = ("1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10001+")
#: The most companies one search imports (`limit`): Pipecorn caps there.
COMPANY_LIMIT_MAX = 1000

# A list id lands in the path: a UUID, so that no value can reshape the URL.
_LIST_ID = re.compile(r"^[0-9a-fA-F-]{36}$")
_NAF = re.compile(r"^\d{2}(\.\d{1,2}[A-Z]?)?$")
_WEBHOOK = re.compile(r"^https?://\S+$")


def _whole(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"`{name}` must be a whole number of 0 or more.")
    return value


def _company_filters(keyword, included_industries, excluded_industries, included_locations,
                     excluded_locations, company_size, min_headcount, max_headcount,
                     min_year_founded, max_year_founded, naf_codes) -> Dict[str, Any]:
    body: Dict[str, Any] = {}
    if keyword is not None:
        if not isinstance(keyword, str) or not keyword.strip():
            raise ValueError("`keyword` must be a non-empty text.")
        body["keyword"] = keyword.strip()
    for name, values in (("included_industries", included_industries),
                         ("excluded_industries", excluded_industries),
                         ("included_locations", included_locations),
                         ("excluded_locations", excluded_locations)):
        if values is not None:
            body[name] = _texts(name, values)
    if company_size is not None:
        sizes = _texts("company_size", company_size)
        unknown = [s for s in sizes if s not in COMPANY_SIZES]
        if unknown:
            raise ValueError(f"`company_size` holds unknown bands {unknown}: accepted "
                             f"{', '.join(COMPANY_SIZES)}.")
        body["company_size"] = sizes
    for name, value in (("min_headcount", min_headcount), ("max_headcount", max_headcount),
                        ("min_year_founded", min_year_founded), ("max_year_founded", max_year_founded)):
        if value is not None:
            body[name] = _whole(name, value)
    if naf_codes is not None:
        codes = _texts("naf_codes", naf_codes)
        bad = [c for c in codes if not _NAF.match(c)]
        if bad:
            raise ValueError(f"`naf_codes` must be NAF rev. 2 codes (62.01Z, 62, 46.5); got {bad}.")
        body["industry_codes"] = [{"system": "naf_rev2", "code": c} for c in codes]
    if not body:
        raise ValueError("A company search needs at least one filter or a `keyword`.")
    return body


class CompaniesMixin:
    """Company searches in Pipecorn's companies database (`live: false`)."""

    def search_companies(self, *, webhook_url: str, name: str,
                         keyword: Optional[str] = None,
                         included_industries: Optional[List[str]] = None,
                         excluded_industries: Optional[List[str]] = None,
                         included_locations: Optional[List[str]] = None,
                         excluded_locations: Optional[List[str]] = None,
                         company_size: Optional[List[str]] = None,
                         min_headcount: Optional[int] = None,
                         max_headcount: Optional[int] = None,
                         min_year_founded: Optional[int] = None,
                         max_year_founded: Optional[int] = None,
                         naf_codes: Optional[List[str]] = None,
                         limit: Optional[int] = None) -> Dict[str, Any]:
        """`POST /accounts/search` — import the companies of Pipecorn's companies database that match
        the filters; answers at once {id, total, preview}. Read them with `get_list` and `id`.
        `webhook_url` is where Pipecorn POSTs the result (it requires one); the read needs none.
        Filters: `keyword`, `included_industries` / `excluded_industries`, `included_locations` /
        `excluded_locations` (location ids), `company_size` (bands), `min_headcount` /
        `max_headcount`, `min_year_founded` / `max_year_founded`, `naf_codes` (French NAF rev. 2) —
        one at least. `limit`: at most this many companies (1 to 1000). No credit: it draws on the
        plan's company import limits."""
        if not isinstance(webhook_url, str) or not _WEBHOOK.match(webhook_url.strip()):
            raise ValueError("`webhook_url` must be an http(s) address.")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("A company search needs a `name`.")
        body: Dict[str, Any] = {"webhook_url": webhook_url.strip(), "name": name.strip()}
        body.update(_company_filters(keyword, included_industries, excluded_industries,
                                     included_locations, excluded_locations, company_size,
                                     min_headcount, max_headcount, min_year_founded,
                                     max_year_founded, naf_codes))
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= COMPANY_LIMIT_MAX:
                raise ValueError(f"`limit` must be an integer from 1 to {COMPANY_LIMIT_MAX}; got {limit!r}.")
            body["limit"] = limit
        body["live"] = False
        return self._call("POST", f"{self.BASE_URL}/accounts/search", json=body)

    def get_list(self, list_id: str) -> Dict[str, Any]:
        """`GET /lists/{list_id}` — a company import and, once `status` is `FINISHED`, its
        `companies` (whole, no pagination) and `companies_not_found`. Free and not rate-limited:
        poll it backing off from 2 s to 30 s."""
        ident = list_id.strip() if isinstance(list_id, str) else ""
        if not _LIST_ID.match(ident):
            raise ValueError("`list_id` must be the id a company search returned (a UUID).")
        return self._call("GET", f"{self.BASE_URL}/lists/{seg(ident, 'list_id')}")

    def preview_companies(self, *, keyword: Optional[str] = None,
                          included_industries: Optional[List[str]] = None,
                          excluded_industries: Optional[List[str]] = None,
                          included_locations: Optional[List[str]] = None,
                          excluded_locations: Optional[List[str]] = None,
                          company_size: Optional[List[str]] = None,
                          min_headcount: Optional[int] = None,
                          max_headcount: Optional[int] = None,
                          min_year_founded: Optional[int] = None,
                          max_year_founded: Optional[int] = None,
                          naf_codes: Optional[List[str]] = None) -> Dict[str, Any]:
        """`POST /accounts/search/preview` — how many companies of Pipecorn's companies database match
        the filters (`total_count`) and up to 25 of them [{company_name, industry, linkedin_id,
        linkedin_url, location, domain, website, employee_count, employee_range, year_founded…}],
        without an import. The same filters as `search_companies`, one at least. Free: no credit, no
        plan limit."""
        body = _company_filters(keyword, included_industries, excluded_industries, included_locations,
                                excluded_locations, company_size, min_headcount, max_headcount,
                                min_year_founded, max_year_founded, naf_codes)
        body["live"] = False
        return self._call("POST", f"{self.BASE_URL}/accounts/search/preview", json=body)
