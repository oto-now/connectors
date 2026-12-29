"""People searches in Pipecorn's own people database: the people at one company (a search, read back
later), and a free preview of a search by filters.

Both run on Pipecorn's DATABASE (`live: false`), never on a LinkedIn or Sales Navigator session: the
client always sends `live: false`, and exposes no way to change it.

- **`search_people_at_company`** (`POST /leads/search`) creates a search and answers `201` at once with
  its id (`message.id`) and `status_url`; the leads are read with `get_search`. A company by its LinkedIn
  page or its LinkedIn id, and at least ONE people filter (Pipecorn answers `400` without one). No credit:
  a search draws on the plan's extraction limits, not on the enrichment balance. With an unknown company,
  Pipecorn answers `200` `{"data": null, "message": "No company found"}` and creates nothing.
- **`get_search`** (`GET /searches/{id}`) reads a search: `search.status` (`ongoing` while it runs,
  `finished`, or an error status), `search.results_ready`, and once ready `leads` [{lead, company}] and
  `pagination`. Free, exempt from the rate limit. A lead carries contact fields (`email`, `email_status`,
  `phone`): serve it through `without_contacts`.
- **`preview_people`** (`POST /leads/advanced_search/preview`) counts the people matching filters and
  returns up to 25 of them, without creating a search. Free: no credit, no plan limit.
- **`advanced_search`** (`POST /leads/advanced_search`) creates a search by the full set of database filters
  (titles or a persona, names, locations, industries, current companies, functions, seniorities, tenure,
  company sizes, keyword) and answers `201` at once with its id (`message.id`): read it with `get_search`,
  like a search at one company. Pipecorn REQUIRES a `webhook_url` and POSTs the leads there; the same leads
  are read back with `get_search`. No credit: it draws on the plan's extraction limits. The filters that
  exist only on LinkedIn (relationships, signals, past titles, experience, company type, headquarters)
  are refused by Pipecorn with `live: false`: the client does not take them.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ...common.path_segment import path_segment as seg

#: Pipecorn's `seniority_levels` and `functions` codes, as its API accepts them.
SENIORITY_LEVELS = ("100", "110", "120", "130", "200", "210", "220", "300", "310", "320")
FUNCTIONS = tuple(str(n) for n in range(1, 27))
#: The most people one search may extract (`limit`).
SEARCH_LIMIT_MAX = 2500
#: The most leads one read of a search returns (`per_page`).
SEARCH_PAGE_MAX = 500
#: Pipecorn's tenure buckets (`years_at_current_company`, `years_in_current_position`).
TENURE_BUCKETS = tuple(str(n) for n in range(1, 9))
#: The company size bands of a people search.
PEOPLE_COMPANY_SIZES = ("1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10001+")
_WEBHOOK = re.compile(r"^https?://\S+$")

# A search id lands in the path: a UUID, so that no value can reshape the URL.
_SEARCH_ID = re.compile(r"^[0-9a-fA-F-]{36}$")
_COMPANY_PAGE = re.compile(r"^https://([a-z]{2,3}\.)?linkedin\.com/(company|school|showcase)/\S+$")
_LINKEDIN_ID = re.compile(r"^\d+$")


def _texts(name: str, values: Any) -> List[str]:
    """A non-empty list of non-empty texts, trimmed, each once."""
    if isinstance(values, str) or not isinstance(values, (list, tuple)) or not values \
            or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError(f"`{name}` must be a non-empty list of texts.")
    return list(dict.fromkeys(v.strip() for v in values))


def _codes(name: str, values: Any, accepted: tuple) -> List[str]:
    codes = _texts(name, [str(v) for v in values] if isinstance(values, (list, tuple)) else values)
    unknown = [c for c in codes if c not in accepted]
    if unknown:
        raise ValueError(f"`{name}` holds unknown codes {unknown}: accepted {', '.join(accepted)}.")
    return codes


def _people_filters(job_titles, excluded_job_titles, seniority_levels, functions, included_locations,
                    excluded_locations) -> Dict[str, Any]:
    body: Dict[str, Any] = {}
    for name, values in (("job_titles", job_titles), ("excluded_job_titles", excluded_job_titles),
                         ("included_locations", included_locations),
                         ("excluded_locations", excluded_locations)):
        if values is not None:
            body[name] = _texts(name, values)
    if seniority_levels is not None:
        body["seniority_levels"] = _codes("seniority_levels", seniority_levels, SENIORITY_LEVELS)
    if functions is not None:
        body["functions"] = _codes("functions", functions, FUNCTIONS)
    return body


def _linkedin_ids(name: str, values: Any) -> List[str]:
    ids = _texts(name, [str(c) for c in values] if isinstance(values, (list, tuple)) else values)
    if not all(_LINKEDIN_ID.match(i) for i in ids):
        raise ValueError(f"`{name}` must list numeric LinkedIn company ids.")
    return ids


class SearchMixin:
    """People searches in Pipecorn's people database (`live: false`)."""

    def search_people_at_company(self, *, name: str,
                                 company_linkedin_url: Optional[str] = None,
                                 company_linkedin_id: Optional[str] = None,
                                 job_titles: Optional[List[str]] = None,
                                 excluded_job_titles: Optional[List[str]] = None,
                                 seniority_levels: Optional[List[str]] = None,
                                 functions: Optional[List[str]] = None,
                                 included_locations: Optional[List[str]] = None,
                                 excluded_locations: Optional[List[str]] = None,
                                 limit: Optional[int] = None) -> Dict[str, Any]:
        """`POST /leads/search` — the people at ONE company, from Pipecorn's people database: creates a
        search and answers at once {message: {id, search_name, expected_profiles_count, created_at},
        status_url}; read its leads with `get_search` and `message.id`. The company by its LinkedIn page
        (`company_linkedin_url`) or its numeric LinkedIn id; at least one people filter: `job_titles`
        (free text matched against the current title), `excluded_job_titles`, `seniority_levels`,
        `functions` (Pipecorn's codes), `included_locations` / `excluded_locations` (database location
        ids such as `country:fr`). `name` names the search. `limit`: at most this many people (1 to
        2500). No credit: it draws on the plan's extraction limits."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("A search needs a `name`.")
        body: Dict[str, Any] = {"name": name.strip()}
        if company_linkedin_url:
            url = company_linkedin_url.strip()
            if not _COMPANY_PAGE.match(url):
                raise ValueError("`company_linkedin_url` must be a LinkedIn company page "
                                 "(https://www.linkedin.com/company/…).")
            body["company_linkedin_url"] = url
        elif company_linkedin_id:
            ident = str(company_linkedin_id).strip()
            if not _LINKEDIN_ID.match(ident):
                raise ValueError("`company_linkedin_id` must be the company's numeric LinkedIn id.")
            body["company_linkedin_id"] = ident
        else:
            raise ValueError("A search needs the company: `company_linkedin_url` or `company_linkedin_id`.")
        filters = _people_filters(job_titles, excluded_job_titles, seniority_levels, functions,
                                  included_locations, excluded_locations)
        if not filters:
            raise ValueError("A search needs at least one people filter: `job_titles`, "
                             "`excluded_job_titles`, `seniority_levels`, `functions`, "
                             "`included_locations` or `excluded_locations`.")
        body.update(filters)
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= SEARCH_LIMIT_MAX:
                raise ValueError(f"`limit` must be an integer from 1 to {SEARCH_LIMIT_MAX}; got {limit!r}.")
            body["limit"] = limit
        body["live"] = False
        return self._call("POST", f"{self.BASE_URL}/leads/search", json=body)

    def get_search(self, search_id: str, *, page: Optional[int] = None,
                   per_page: Optional[int] = None) -> Dict[str, Any]:
        """`GET /searches/{search_id}` — a search and, once `search.results_ready`, its `leads`
        [{lead, company}] with `pagination` {page, per_page, total_count, has_more}. While it runs,
        only `search` (`status: ongoing`). Free; poll it backing off from 2 s to 30 s. A lead carries
        contact fields: serve it through `without_contacts`."""
        ident = search_id.strip() if isinstance(search_id, str) else ""
        if not _SEARCH_ID.match(ident):
            raise ValueError("`search_id` must be the id a search returned (a UUID).")
        params: Dict[str, Any] = {}
        if page is not None:
            if isinstance(page, bool) or not isinstance(page, int) or page < 1:
                raise ValueError(f"`page` must be an integer of 1 or more; got {page!r}.")
            params["page"] = page
        if per_page is not None:
            if isinstance(per_page, bool) or not isinstance(per_page, int) \
                    or not 1 <= per_page <= SEARCH_PAGE_MAX:
                raise ValueError(f"`per_page` must be an integer from 1 to {SEARCH_PAGE_MAX}; "
                                 f"got {per_page!r}.")
            params["per_page"] = per_page
        query = "&".join(f"{k}={v}" for k, v in params.items())
        return self._call("GET", f"{self.BASE_URL}/searches/{seg(ident, 'search_id')}" + (f"?{query}" if query else ""))

    def preview_people(self, *, included_companies: Optional[List[str]] = None,
                       job_titles: Optional[List[str]] = None,
                       excluded_job_titles: Optional[List[str]] = None,
                       seniority_levels: Optional[List[str]] = None,
                       functions: Optional[List[str]] = None,
                       included_locations: Optional[List[str]] = None,
                       excluded_locations: Optional[List[str]] = None,
                       keyword: Optional[str] = None) -> Dict[str, Any]:
        """`POST /leads/advanced_search/preview` — how many people of Pipecorn's people database match
        the filters (`total_count`) and up to 25 of them [{full_name, headline, current_company,
        current_title, linkedin_id, profile_url}], without creating a search. `included_companies`:
        numeric LinkedIn ids of their current company. At least one filter or `keyword`. Free: no
        credit, no plan limit."""
        body = _people_filters(job_titles, excluded_job_titles, seniority_levels, functions,
                               included_locations, excluded_locations)
        if included_companies is not None:
            ids = _texts("included_companies", [str(c) for c in included_companies]
                         if isinstance(included_companies, (list, tuple)) else included_companies)
            if not all(_LINKEDIN_ID.match(i) for i in ids):
                raise ValueError("`included_companies` must list numeric LinkedIn company ids.")
            body["included_companies"] = ids
        if keyword is not None:
            if not isinstance(keyword, str) or not keyword.strip():
                raise ValueError("`keyword` must be a non-empty text.")
            body["keyword"] = keyword.strip()
        if not body:
            raise ValueError("A preview needs at least one filter or a `keyword`.")
        body["live"] = False
        return self._call("POST", f"{self.BASE_URL}/leads/advanced_search/preview", json=body)

    def advanced_search(self, *, webhook_url: str, name: Optional[str] = None,
                        keyword: Optional[str] = None, persona_id: Optional[str] = None,
                        job_titles: Optional[List[str]] = None,
                        excluded_job_titles: Optional[List[str]] = None,
                        first_name: Optional[str] = None, last_name: Optional[str] = None,
                        included_locations: Optional[List[str]] = None,
                        excluded_locations: Optional[List[str]] = None,
                        included_industries: Optional[List[str]] = None,
                        excluded_industries: Optional[List[str]] = None,
                        included_companies: Optional[List[str]] = None,
                        excluded_companies: Optional[List[str]] = None,
                        functions: Optional[List[str]] = None,
                        seniority_levels: Optional[List[str]] = None,
                        years_at_current_company: Optional[List[str]] = None,
                        years_in_current_position: Optional[List[str]] = None,
                        company_size: Optional[List[str]] = None,
                        limit: Optional[int] = None) -> Dict[str, Any]:
        """`POST /leads/advanced_search` — a people search in Pipecorn's people database by the full set
        of filters; answers at once {message: {id, search_name, expected_profiles_count}, status_url}: read
        its leads with `get_search` and `message.id`. `webhook_url` is where Pipecorn POSTs the leads (it
        requires one); the read needs none. Filters, one at least: `keyword`, `persona_id` (a persona's
        titles, never with `job_titles` / `excluded_job_titles`), `job_titles`, `excluded_job_titles`,
        `first_name`, `last_name`, `included_locations` / `excluded_locations` (database location ids
        such as `country:fr`), `included_industries` / `excluded_industries` (LinkedIn industry ids),
        `included_companies` / `excluded_companies` (numeric LinkedIn ids of the current company),
        `functions`, `seniority_levels`, `years_at_current_company`, `years_in_current_position` (buckets
        1 to 8), `company_size` (bands). `limit`: at most this many people (1 to 2500; Pipecorn's default
        is the estimated size, up to 2500). No credit: the plan's extraction limits."""
        if not isinstance(webhook_url, str) or not _WEBHOOK.match(webhook_url.strip()):
            raise ValueError("`webhook_url` must be an http(s) address.")
        body: Dict[str, Any] = {"webhook_url": webhook_url.strip()}
        if name is not None:
            if not isinstance(name, str) or not name.strip():
                raise ValueError("`name` must be a non-empty text.")
            body["name"] = name.strip()
        filters: Dict[str, Any] = _people_filters(job_titles, excluded_job_titles, seniority_levels,
                                                  functions, included_locations, excluded_locations)
        for key, value in (("keyword", keyword), ("first_name", first_name), ("last_name", last_name)):
            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"`{key}` must be a non-empty text.")
                filters[key] = value.strip()
        if persona_id is not None:
            if job_titles is not None or excluded_job_titles is not None:
                raise ValueError("`persona_id` brings its own job titles: give it without `job_titles` "
                                 "and `excluded_job_titles`.")
            ident = persona_id.strip() if isinstance(persona_id, str) else ""
            if not _SEARCH_ID.match(ident):
                raise ValueError("`persona_id` must be a persona's uuid.")
            filters["persona_id"] = ident
        for key, value in (("included_industries", included_industries),
                           ("excluded_industries", excluded_industries)):
            if value is not None:
                filters[key] = _texts(key, value)
        for key, value in (("included_companies", included_companies),
                           ("excluded_companies", excluded_companies)):
            if value is not None:
                filters[key] = _linkedin_ids(key, value)
        for key, value in (("years_at_current_company", years_at_current_company),
                           ("years_in_current_position", years_in_current_position)):
            if value is not None:
                filters[key] = _codes(key, value, TENURE_BUCKETS)
        if company_size is not None:
            filters["company_size"] = _codes("company_size", company_size, PEOPLE_COMPANY_SIZES)
        if not filters:
            raise ValueError("An advanced search needs at least one filter or a `keyword`.")
        body.update(filters)
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= SEARCH_LIMIT_MAX:
                raise ValueError(f"`limit` must be an integer from 1 to {SEARCH_LIMIT_MAX}; got {limit!r}.")
            body["limit"] = limit
        body["live"] = False
        return self._call("POST", f"{self.BASE_URL}/leads/advanced_search", json=body)
