"""LinkedIn search (classic / sales navigator / recruiter) and facets.

Extracted from `client.py` (split by domain, frozen public surface):
the bodies are unchanged. This mixin is never instantiated on its own — it is
composed into `UnipileClient`, which provides the transport (`_request`,
`_acct`, `_norm`, `_by_shape`, `session`).
"""

from __future__ import annotations

from typing import Any, Optional

from ..const import _API_PREFIX, _SCRAPE_TIMEOUT, _URL_SEARCH_TIMEOUT
from ..errors import UnipileError
from ..open_addresses import without_open_addresses
from .recruiter import PEOPLE_SEARCH_FIELDS, SEARCH_WRITES, _only

# The function of the description `linkedin_unipile` that describes each search: one per
# product and category (Recruiter has no companies search), and one per product by pasted URL.
SEARCH_FUNCTIONS = {
    ("classic", "people"): "search_people",
    ("classic", "companies"): "search_companies",
    ("sales_navigator", "people"): "search_sales_navigator_people",
    ("sales_navigator", "companies"): "search_sales_navigator_companies",
    ("recruiter", "people"): "search_recruiter_people",
}
SEARCH_BY_URL_FUNCTIONS = {
    "classic": "search_by_url",
    "sales_navigator": "search_sales_navigator_by_url",
    "recruiter": "search_recruiter_by_url",
}


class _SearchMixin:
    """LinkedIn search (classic / sales navigator / recruiter) and facets."""

    def resolve_facet(
        self, facet_type: str, keywords: str, limit: int = 100
    ) -> list[dict]:
        """Resolve a name into LinkedIn facet candidates (v2:
        `GET /v2/{account}/linkedin/search/parameters`). Returns `[{id, name}]` —
        the `name` is the readable LABEL ("Microsoft Excel"), essential for
        an agent to DISAMBIGUATE (e.g. 6 candidates for "Microsoft Excel"): the
        response carries the label under `name` (not `title`, historically null)."""
        params = {"type": facet_type, "keywords": keywords, "limit": limit}
        data = self._request(
            "GET", self._acct("/linkedin/search/parameters"), params=params
        )
        items = (data or {}).get("data") or (data or {}).get("items") or []
        return [{"id": it.get("id"),
                 "name": it.get("name") or it.get("title")} for it in items]

    def _recruiter_facets(self, facet_type: str, values: Optional[list[str]],
                          notes: Optional[list[str]] = None) -> list[dict]:
        """Recruiter filter values as `{id, name?}`: a numeric id passes as is, a name is resolved by the
        Recruiter parameters (`POST /linkedin/recruiter/search/parameters`, source SEARCH), the reference's
        source of these ids, which also gives the label (`name`). Several matches: the one whose label IS
        the name, else the first — and `notes` says which was kept and lists the others with their ids,
        so the caller can pass the one meant."""
        out: list[dict] = []
        for v in values or []:
            v = str(v).strip()
            if v.isdigit():
                out.append({"id": v})
                continue
            found = (self.recruiter_search_parameters(facet_type, "SEARCH", keywords=v) or {})
            items = [it for it in (found.get("items") or found.get("data") or []) if it.get("id")]
            if not items:
                raise UnipileError(f"Recruiter filter {facet_type} not found for: {v!r}")
            exact = [it for it in items if str(it.get("name") or "").casefold() == v.casefold()]
            chosen = exact[0] if len(exact) == 1 else items[0]
            if len(items) > 1 and len(exact) != 1 and notes is not None:
                others = [it for it in items if it is not chosen][:5]
                notes.append(
                    f"{facet_type.lower()} {v!r}: {len(items)} Recruiter filters match; kept "
                    f"{chosen.get('name')!r} (id {chosen['id']}). Others: "
                    + ", ".join(f"{it.get('name')!r} (id {it['id']})" for it in others)
                    + " — pass the id of the one meant.")
            out.append({"id": str(chosen["id"]), "name": chosen.get("name")})
        return out

    def _as_facet_ids(self, facet_type: str, values: Optional[list[str]]) -> list[str]:
        if not values:
            return []
        out: list[str] = []
        for v in values:
            v = str(v).strip()
            if v.isdigit():
                out.append(v)
                continue
            matches = self.resolve_facet(facet_type, v)
            if not matches:
                raise UnipileError(f"Facet {facet_type} not found for: {v!r}")
            out.append(str(matches[0]["id"]))
        return out

    # ---- search ----------------------------------------------------------

    def search(
        self,
        keywords: Optional[str] = None,
        category: str = "people",
        company: Optional[list[str]] = None,
        location: Optional[list[str]] = None,
        cursor: Optional[str] = None,
        api: str = "classic",
        network_distance: Optional[list[int]] = None,
        url: Optional[str] = None,
        advanced_keywords: Optional[dict] = None,
        industry: Optional[dict] = None,
        skills: Optional[list] = None,
        recruiter_filters: Optional[dict] = None,
        recruiter_lookup: str = "classic",
    ) -> dict:
        """LinkedIn search. `company`/`location`/`industry`/`skills` = names (resolved
        into facets) or numeric ids; `industry`/`skills` also accept a dict
        `{include?, exclude?}`. The encoding shapes vary by PRODUCT and by
        FACET (verified live, see `_facet_field`) — the caller just passes names/ids.

        `recruiter_filters` (Recruiter people search only): the other fields of the Recruiter
        body, as the v2 reference names them and shapes them (`spotlights` such as
        OPEN_TO_WORK, `job_title` / `occupation` with their `preferences`, `seniority`,
        `years_of_experience`…), sent as given. A field also built from the arguments above
        (`location`, `current_company`, `industry`, `skills`, `network_distance`, `keywords`)
        is refused: it is given once.

        `recruiter_lookup` (api='recruiter'): where `company`/`location`/`industry`/`skills` take their
        ids, and the shape they are sent in.
        - "classic" (default, A — proven on a real Recruiter seat): the classic facet lookup
          (`resolve_facet`); `location`/`current_company` `[{id}]`, `industry` `{include, exclude}`,
          `skills` `[{name: <id>}]` (the field is called name but carries the id).
        - "recruiter" (B — the v2 reference's shape, not yet run on a real seat): the Recruiter
          parameters (`recruiter_search_parameters`, source SEARCH); `skills` `[{name: <label>, id}]`;
          a name matching several parameters is said in `warnings`."""
        if recruiter_lookup not in ("classic", "recruiter"):
            raise UnipileError("search: recruiter_lookup must be 'classic' or 'recruiter'.")
        prefix = _API_PREFIX.get(api, _API_PREFIX["classic"])
        api_norm = api if api in _API_PREFIX else "classic"
        cat = "companies" if category == "companies" else "people"
        function = SEARCH_FUNCTIONS.get((api_norm, cat))
        if recruiter_filters and (api_norm != "recruiter" or cat != "people" or url):
            raise UnipileError(
                "search: recruiter_filters apply to the Recruiter people search only "
                "(api='recruiter', category='people', no url).")
        extra = _only("recruiter search", recruiter_filters, PEOPLE_SEARCH_FIELDS)
        writes = sorted(k for k in extra if k in SEARCH_WRITES)
        if writes:
            raise UnipileError(
                f"search: {', '.join(writes)} would save on the Recruiter account: a search only reads.")
        if advanced_keywords and api_norm == "recruiter" and not url:
            raise UnipileError(
                "search: advanced_keywords is not a field of the Recruiter search: pass first_name, last_name, "
                "job_title, company or school in recruiter_filters.")
        if function is None and not url:
            raise UnipileError(
                f"search: api={api!r} has no {cat} search (Unipile v2 serves people "
                "only for Recruiter). Use category='people', or api='classic' / "
                "'sales_navigator' for companies.")
        # #238: CURSOR-ONLY pagination. The cursor ALREADY encodes the whole request
        # (keywords + facets). We do NOT rebuild the body and do NOT re-resolve
        # the facets (each name→id = an upstream GET; stacked, they made the Recruiter
        # pages time out at 180s). We just send the cursor to the product's
        # structured endpoint. (A search by `url` doesn't produce a
        # cursor → all pagination is structured.)
        if cursor:
            return without_open_addresses(function, self._norm(self._request(
                "POST", self._acct(f"{prefix}/{cat}"),
                params={"cursor": cursor}, json={}, timeout=_SCRAPE_TIMEOUT)), listed=True)
        params: dict[str, Any] = {}

        # Search by pasted URL: the product's from-url endpoint, body {url}.
        if url:
            try:
                return without_open_addresses(
                    SEARCH_BY_URL_FUNCTIONS[api_norm], self._norm(self._request(
                        "POST", self._acct(prefix), params=params, json={"url": url},
                        timeout=_URL_SEARCH_TIMEOUT)), listed=True)
            except UnipileError as e:
                # Network/timeout WITHOUT HTTP status = the from-url endpoint never
                # answered → most likely an expired/dead searchContextId (#238).
                # CLEAN, actionable error instead of an opaque MCP timeout.
                if getattr(e, "status_code", None) is None:
                    raise UnipileError(
                        "Recruiter search by URL unreachable — the search "
                        "context (the URL's searchContextId) has probably expired "
                        "on the LinkedIn side. Regenerate the URL from your Recruiter history, "
                        "or switch to the STRUCTURED search (api='recruiter' + "
                        "keywords/company/location) then paginate by cursor.") from e
                raise

        path = f"{prefix}/{cat}"
        body: dict[str, Any] = {}
        if keywords:
            body["keywords"] = keywords
        if advanced_keywords:
            ak = {k: v for k, v in advanced_keywords.items() if v}
            if ak:
                body["advanced_keywords"] = ak
        # ⚠️ The SHAPE of the facets (location/company/industry) differs per product
        # (v2 API contract verified live) — see `_facet_field`:
        #   classic          : flat list of ids ["123"] (inclusion only)
        #   sales_navigator  : {include:[ids], exclude:[ids]}
        #   recruiter        : A (default, proven live) per facet, classic ids; B
        #                      (`recruiter_lookup="recruiter"`) the reference's shape
        notes: list[str] = []
        loc = self._facet_field("LOCATION", location, api_norm, notes=notes,
                                  lookup=recruiter_lookup)
        if loc is not None:
            body["location"] = loc
        ind = self._facet_field(
            "INDUSTRY", industry, api_norm, notes=notes, lookup=recruiter_lookup,
            dict_input=True,  # `industry` is a dict {include?, exclude?}
        )
        if ind is not None:
            body["industry"] = ind
        comp = self._facet_field("COMPANY", company, api_norm, notes=notes,
                                   lookup=recruiter_lookup)
        if comp is not None:
            # people-search: current EMPLOYER filter (`current_company`);
            # companies-search: the company filter doesn't exist (we omit it).
            if cat == "people":
                body["current_company"] = comp
        if cat == "people" and network_distance:
            body["network_distance"] = [int(d) for d in network_distance]
        if cat == "people":
            # `skills` = SAME per-product facet encoding as location/industry
            # (`_facet_field`; recruiter A `[{name: <id>}]`, B `[{name, id}]`; exclusion by `priority:
            # "DOESNT_HAVE"`). Accepts names/ids OR dict `{include?, exclude?}`.
            sk = self._facet_field("SKILL", skills, api_norm, notes=notes, lookup=recruiter_lookup,
                                   dict_input=isinstance(skills, dict))
            if sk is not None:
                body["skills"] = sk
        twice = sorted(k for k in extra if k in body)
        if twice:
            raise UnipileError(
                f"search: {', '.join(twice)} given both as an argument and in "
                "recruiter_filters: give it once.")
        body.update(extra)
        res = without_open_addresses(function, self._norm(self._request(
            "POST", self._acct(path), params=params, json=body,
            timeout=_SCRAPE_TIMEOUT,
        )), listed=True)
        if notes and isinstance(res, dict):
            # A name matched several Recruiter filters: which one was kept, and the others.
            res["warnings"] = [*(res.get("warnings") or []), *notes]
        return res

    def _facet_field(self, facet_type: str, value, api: str,
                     dict_input: bool = False, notes: Optional[list[str]] = None,
                     lookup: str = "classic"):
        """Encode a facet filter according to the PRODUCT (v2 contract verified live).

        `value` = list of names/ids (default) OR dict `{include?, exclude?}` of
        names/ids (`dict_input=True`, for `industry`). Returns the value ready for
        the body, or None if nothing. `exclude` on `classic` RAISES (the classic API has
        no exclusion — concatenating include+exclude returned the EXCLUDED ones, wrong
        silently)."""
        if api == "recruiter" and lookup == "recruiter":
            return self._recruiter_facet_field(facet_type, value, dict_input, notes)
        if dict_input:
            inc = self._as_facet_ids(facet_type, (value or {}).get("include"))
            exc = self._as_facet_ids(facet_type, (value or {}).get("exclude"))
        else:
            inc = self._as_facet_ids(facet_type, value)
            exc = []
        if not inc and not exc:
            return None
        if api == "classic":
            if exc:
                raise UnipileError(
                    f"exclusion not supported by api='classic' for {facet_type.lower()}: "
                    "the LinkedIn classic API only accepts an INCLUDE list. Remove "
                    "`exclude`, or use api='sales_navigator' / 'recruiter'.")
            return inc  # flat list of ids
        if api == "sales_navigator":
            out: dict[str, Any] = {}
            if inc:
                out["include"] = inc
            if exc:
                out["exclude"] = exc
            return out
        if api == "recruiter":
            # A — the shape proven on a real Recruiter seat, per FACET:
            #   INDUSTRY → `{include:[ids], exclude:[ids]}`; SKILL → `[{name: <id>}]` (the field is
            #   called `name` but carries the classic facet id); LOCATION/COMPANY → `[{id}]`.
            # Exclusion everywhere via `priority: "DOESNT_HAVE"`.
            if facet_type == "INDUSTRY":
                out2: dict[str, Any] = {}
                if inc:
                    out2["include"] = inc
                if exc:
                    out2["exclude"] = exc
                return out2
            key = "name" if facet_type == "SKILL" else "id"
            return [{key: i} for i in inc] + [{key: i, "priority": "DOESNT_HAVE"} for i in exc]
        raise UnipileError(f"search: unknown product {api!r}.")

    def _recruiter_facet_field(self, facet_type: str, value, dict_input: bool,
                               notes: Optional[list[str]] = None):
        """A Recruiter filter, in the shape of `performRecruiterPeopleSearch`, names resolved by the Recruiter
        parameters: `industry` `{include, exclude}` of ids; `location` and `current_company` `[{id}]`;
        `skills` `[{name, id}]` — `name` (required) is the skill's label, as the parameters return it, so a
        skill is given by NAME (a bare id has no label: refused, pointing to `recruiter_filters.skills`).
        Exclusion: `priority: "DOESNT_HAVE"`."""
        if dict_input:
            inc = self._recruiter_facets(facet_type, (value or {}).get("include"), notes)
            exc = self._recruiter_facets(facet_type, (value or {}).get("exclude"), notes)
        else:
            inc, exc = self._recruiter_facets(facet_type, value, notes), []
        if not inc and not exc:
            return None
        if facet_type == "INDUSTRY":
            out: dict[str, Any] = {}
            if inc:
                out["include"] = [f["id"] for f in inc]
            if exc:
                out["exclude"] = [f["id"] for f in exc]
            return out
        if facet_type != "SKILL":
            return [{"id": f["id"]} for f in inc] + [
                {"id": f["id"], "priority": "DOESNT_HAVE"} for f in exc]
        bare = [f["id"] for f in inc + exc if not f.get("name")]
        if bare:
            raise UnipileError(
                f"search: skill id(s) {', '.join(bare)} without a name: the Recruiter search takes a skill "
                "by its name (`name` required). Pass the skill's name, or "
                "recruiter_filters.skills [{name, id}].")

        def one(f: dict) -> dict:
            return {"name": f["name"], "id": f["id"]}
        return [one(f) for f in inc] + [{**one(f), "priority": "DOESNT_HAVE"} for f in exc]
