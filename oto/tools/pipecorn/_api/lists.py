"""The account's company lists: the index, a list created from named companies, companies appended.

All in Pipecorn's DATABASE (`live: false`), never on a LinkedIn or Sales Navigator session: Pipecorn's own
default (`live: true`) would also write a Sales Navigator list; the client always sends `live: false`, and
exposes no way to change it.

- **`list_lists`** (`GET /lists`) — the account's lists, newest first, a page at a time [{id, name,
  linkedin_id, type, status, created_at, updated_at}] with `pagination`. Free.
- **`create_list`** (`POST /lists`) — a company list from named companies [{name, domain?, country_code?,
  linkedin_url?}], matched in the background: answers `201` with the list (`status` NOT_STARTED), read back
  with `get_list` until `FINISHED`. No credit: matching draws on the plan's company import limits.
- **`update_list`** (`PUT /lists/{id}`) — appends companies (those already there are not duplicated) and
  restarts the import.

`webhook_url` is optional on both: Pipecorn POSTs there when the import is done.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ._common import page_query, uuid

#: The keys a company of a list may carry.
COMPANY_KEYS = ("name", "domain", "country_code", "linkedin_url")

_WEBHOOK = re.compile(r"^https?://\S+$")
_COUNTRY = re.compile(r"^[A-Z]{2}$")


def _companies(companies: Any) -> List[Dict[str, str]]:
    if isinstance(companies, (str, dict)) or not isinstance(companies, (list, tuple)) or not companies:
        raise ValueError("`companies` must be a non-empty list of {name, domain?, country_code?, linkedin_url?}.")
    out = []
    for c in companies:
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c["name"].strip():
            raise ValueError("Each company must be an object with a `name`.")
        unknown = sorted(set(c) - set(COMPANY_KEYS))
        if unknown:
            raise ValueError(f"A company takes {', '.join(COMPANY_KEYS)}; got {unknown}.")
        item = {}
        for k in COMPANY_KEYS:
            v = c.get(k)
            if v is None:
                continue
            if not isinstance(v, str) or not v.strip():
                raise ValueError(f"A company's `{k}` must be a non-empty text.")
            item[k] = v.strip()
        if "country_code" in item and not _COUNTRY.match(item["country_code"]):
            raise ValueError(f"A company's `country_code` is two capital letters (FR); got {item['country_code']!r}.")
        out.append(item)
    return out


def _webhook(body: Dict[str, Any], webhook_url: Optional[str]) -> None:
    if webhook_url is not None:
        if not isinstance(webhook_url, str) or not _WEBHOOK.match(webhook_url.strip()):
            raise ValueError("`webhook_url` must be an http(s) address.")
        body["webhook_url"] = webhook_url.strip()


class ListsMixin:
    """The account's company lists (`live: false`)."""

    def list_lists(self, *, page: Optional[int] = None, per_page: Optional[int] = None,
                   cursor: Optional[str] = None) -> Dict[str, Any]:
        """`GET /lists` — the account's lists, newest first: {lists: [{id, name, linkedin_id, type, status,
        created_at, updated_at}], pagination}. `per_page` at most 500; `cursor` from
        `pagination.next_cursor`. Free."""
        return self._call("GET", f"{self.BASE_URL}/lists" + page_query(page, per_page, cursor))

    def create_list(self, *, name: str, companies: List[Dict[str, str]],
                    webhook_url: Optional[str] = None) -> Dict[str, Any]:
        """`POST /lists` — a company list from named companies [{name, domain, country_code, linkedin_url}]
        (a LinkedIn page is a sure match, a domain or a country helps), matched against Pipecorn's database
        in the background; answers the list ({id, status: NOT_STARTED…}): read it with `get_list` until
        `FINISHED`. No credit: the plan's company import limits."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("A list needs a `name`.")
        body: Dict[str, Any] = {"name": name.strip(), "companies": _companies(companies)}
        _webhook(body, webhook_url)
        body["live"] = False
        return self._call("POST", f"{self.BASE_URL}/lists", json=body)

    def update_list(self, list_id: str, *, companies: List[Dict[str, str]],
                    webhook_url: Optional[str] = None) -> Dict[str, Any]:
        """`PUT /lists/{list_id}` — append companies to a list (those already in it are not duplicated)
        and restart its import; answers the list. `webhook_url` replaces the list's when given."""
        ident = uuid("list_id", list_id)
        body: Dict[str, Any] = {"companies": _companies(companies)}
        _webhook(body, webhook_url)
        body["live"] = False
        return self._call("PUT", f"{self.BASE_URL}/lists/{ident}", json=body)
