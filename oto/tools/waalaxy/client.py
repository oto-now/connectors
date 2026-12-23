"""Waalaxy REST API client — https://docs.waalaxy.com/api

Waalaxy automates LinkedIn prospecting (invitations, messages, email
sequences). Its public API has two generations, both wrapped here:

- **`/v1`** (beta, Advanced plan): prospect lists CRUD, prospects (search,
  filter values, get, update, prospection state, custom variables, move,
  do-not-contact, delete, import by LinkedIn URL, email finder), campaigns
  (list, create-and-launch, get, rename, pause, resume, archive, their
  prospects, add prospects, change a step) and the sequence templates they
  run, message templates CRUD, email accounts and signatures, dashboard
  statistics (totals and per day), cloud imports from LinkedIn, working
  settings, billing (next invoice, email finder credits). Methods live in the
  `_api/*` mixins, one per business object.
- **The four routes without `/v1`** (deprecated, no Advanced plan needed):
  `test_connection`, `list_prospect_lists`, `list_campaigns` (running/paused
  only), `add_prospects`. Kept as they are for keys below the Advanced plan.

Auth: `Authorization: Bearer <key>` (app → Settings → CRM Sync → Generate
API key, shown once; `zpka_…`). One key = one Waalaxy user, hence one LinkedIn
account. Base URL `https://developers.waalaxy.com` (the OpenAPI `servers`).
Methods return the parsed JSON body as-is (`None` for an empty 204).

## Protocol facts that shape a caller

- **Plan**: every `/v1` route answers 403 with problem code
  `PLAN_UPGRADE_REQUIRED` below the Advanced plan →
  `WaalaxyPlanUpgradeRequired`. A 403 `FORBIDDEN` is a write with a read-only
  key (`get_connection().canWrite` says which one the key is).
- **Errors** are RFC 9457 problems `{type, title, status, code, detail,
  errors?, requestId}`; `code` comes from a closed list (`problem_code`).
- **Rate limits** (per account): 60 requests/min, bulk writes 30/hour,
  20 campaigns and 20 cloud imports a day, one import at a time, email finder
  20/min and 300/day. A 429 carries `Retry-After`: a READ waits and retries
  when the wait is short (`_RETRY_MAX_WAIT`, at most `_RETRY_MAX` times),
  otherwise raises with `retry_after` set. A write is never retried: the
  documentation does not say that a 429 comes before any effect.
- **Redirects** are never followed: a 3xx answer is an error.
- **Pagination**: `offset` + `limit` (1–100, default 50), answer `{items,
  hasMore, total?}` — `iter_pages` walks it.
- ⚠️ `add_prospects` (legacy) and `import_prospects_by_url` answer **HTTP 200
  even when every item failed**: the outcome is per item (`importCode` /
  `importStatus`, and the campaign code when a campaign was given).
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, Iterator, List, Optional

import requests

from ..common.credentials import require
from ..common.errors import UpstreamHTTPError
from ..common.url_guard import refuse_redirect
from ._api.campaigns import CampaignsMixin
from ._api.misc import MiscMixin
from ._api.prospects import ProspectsMixin

__all__ = ["WaalaxyClient", "WaalaxyPlanUpgradeRequired", "problem_code", "BASE_URL",
           "IMPORT_CODES", "ADD_TO_CAMPAIGN_CODES", "CUSTOM_VARIABLE_MAX_LEN"]

BASE_URL = "https://developers.waalaxy.com"

IMPORT_CODES = (
    "success", "duplicated_prospect", "prospect_successfully_moved_to_another_list",
    "failed_to_change_prospect_list", "server_error", "profile_deleted",
    "unknown_error", "max_limit_crm", "custom_variable_exceeds_1000_chars",
)
ADD_TO_CAMPAIGN_CODES = (
    "success", "cant_add_prospect_campaign_not_exist",
    "cant_add_prospect_campaign_is_archived", "prospect_does_not_match_preconditions",
    "already_in_campaign", "unknown_error",
)
CUSTOM_VARIABLE_MAX_LEN = 1000

PLAN_UPGRADE_REQUIRED = "PLAN_UPGRADE_REQUIRED"
#: The reads sent as a POST; every other method than GET writes.
_POST_READS = frozenset({"/v1/prospects/search"})


def problem_code(err: BaseException) -> Optional[str]:
    """The problem `code` of a `/v1` error (`PLAN_UPGRADE_REQUIRED`, `FORBIDDEN`,
    `RATE_LIMITED`, `NAME_TAKEN`…), `None` when the body carries none (legacy
    routes, gateway pages)."""
    body = getattr(err, "body", None)
    code = body.get("code") if isinstance(body, dict) else None
    return code if isinstance(code, str) else None


class WaalaxyPlanUpgradeRequired(UpstreamHTTPError):
    """403 `PLAN_UPGRADE_REQUIRED`: the key's Waalaxy plan is below Advanced, which
    every `/v1` route needs. The four legacy routes still answer for it."""

    def __init__(self, base: UpstreamHTTPError):
        super().__init__(base.status_code, base.body, service=base.service,
                         method=base.method, url=base.url, retry_after=base.retry_after)
        self.args = ("waalaxy HTTP 403 PLAN_UPGRADE_REQUIRED: this operation needs the "
                     "Waalaxy Advanced plan (or above) on the account of the API key",)


class WaalaxyClient(CampaignsMixin, ProspectsMixin, MiscMixin):
    BASE_URL = BASE_URL

    _HTTP_TIMEOUT = (10, 60)  # (connect, read) — never wait indefinitely
    _RETRY_MAX = 2            # retries of a READ on a 429 whose Retry-After is short
    _RETRY_MAX_WAIT = 10.0    # seconds: a longer Retry-After raises at once
    _RETRY_DEFAULT_WAIT = 2.0  # a 429 without a readable Retry-After
    _sleep: Callable[[float], None] = staticmethod(time.sleep)

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = require(api_key, "WAALAXY_API_KEY")

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}

    def _request(self, method: str, path: str, *, json: Any = None,
                 params: Optional[Dict[str, Any]] = None) -> Any:
        query = {k: v for k, v in (params or {}).items() if v is not None} or None
        reads = method == "GET" or path in _POST_READS
        attempt = 0
        while True:
            resp = requests.request(method, f"{self.BASE_URL}{path}", headers=self._headers(),
                                    json=json, params=query, timeout=self._HTTP_TIMEOUT,
                                    allow_redirects=False)
            refuse_redirect(resp, service="waalaxy")
            if resp.status_code < 400:
                break
            err = UpstreamHTTPError.from_response(resp, service="waalaxy", method=method,
                                                  url=f"{self.BASE_URL}{path}")
            if reads and resp.status_code == 429 and attempt < self._RETRY_MAX:
                wait = err.retry_after if err.retry_after is not None else self._RETRY_DEFAULT_WAIT
                if wait <= self._RETRY_MAX_WAIT:
                    attempt += 1
                    self._sleep(wait)
                    continue
            if resp.status_code == 403 and problem_code(err) == PLAN_UPGRADE_REQUIRED:
                raise WaalaxyPlanUpgradeRequired(err)
            raise err
        if not resp.content:
            return None
        try:
            return resp.json()
        except ValueError:
            # A 2xx that is not JSON (gateway HTML page…) is an upstream fault, not
            # a caller error — keep it out of the ValueError → INVALID_PARAMS path.
            raise UpstreamHTTPError(resp.status_code, resp.text[:500], service="waalaxy")

    @staticmethod
    def iter_pages(fetch: Callable[..., Any], *, page_size: int = 100,
                   max_items: Optional[int] = None, **kwargs: Any) -> Iterator[Dict[str, Any]]:
        """Yield the `items` of every page of a paginated `/v1` method
        (`fetch(offset=…, limit=…, **kwargs)` answering `{items, hasMore}`), until
        `hasMore` is false or `max_items` items were yielded. Each page is one request:
        mind the 60 requests/min of the account."""
        offset, yielded = 0, 0
        while True:
            page = fetch(offset=offset, limit=page_size, **kwargs) or {}
            items = page.get("items") or []
            for item in items:
                if max_items is not None and yielded >= max_items:
                    return
                yield item
                yielded += 1
            if not page.get("hasMore") or not items:
                return
            offset += len(items)

    # --- legacy routes (deprecated, no Advanced plan needed) -----------------

    def test_connection(self) -> Any:
        """`GET /integrations/test` — the legacy probe. Returns the bare literal `true`."""
        return self._request("GET", "/integrations/test")

    def list_prospect_lists(self) -> List[Dict[str, Any]]:
        """`GET /prospectLists/getProspectLists` — every list of the key's user:
        `[{_id, user, name, totalProspects, iconColor, iconLabel}]`."""
        return self._request("GET", "/prospectLists/getProspectLists")

    def list_campaigns(self) -> Dict[str, Any]:
        """`GET /campaigns/getAll` — `{total, campaigns: [{_id, name}]}`.
        ⚠️ Only `running`/`paused` campaigns; archived/finished ones are absent."""
        return self._request("GET", "/campaigns/getAll")

    @staticmethod
    def build_add_prospects_body(
        prospects: List[Dict[str, Any]],
        prospect_list_id: str,
        *,
        origin: str = "oto",
        campaign_id: Optional[str] = None,
        can_create_duplicates: Optional[bool] = None,
        move_duplicates_to_other_list: Optional[bool] = None,
        should_overwrite_custom_profile_data: Optional[bool] = None,
        add_existing_prospect_in_campaign: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Pure: validate and build the exact wire body of `add_prospects`
        (no network). Shared by the real call and the MCP layer's dry_run so a
        preview can never diverge from what is POSTed."""
        if not prospects:
            raise ValueError("prospects must contain at least one prospect")
        if not prospect_list_id:
            raise ValueError("prospect_list_id is required")
        if not origin:
            raise ValueError("origin must be a non-empty label")
        for i, p in enumerate(prospects):
            if not isinstance(p, dict) or not p.get("url"):
                raise ValueError(f"prospects[{i}] must have a LinkedIn profile `url`")
            for v in p.get("customVariables") or ():
                if not isinstance(v, dict) or "label" not in v or "value" not in v:
                    raise ValueError(f"prospects[{i}].customVariables items need `label` and `value`")
                if len(str(v["value"])) > CUSTOM_VARIABLE_MAX_LEN:
                    raise ValueError(
                        f"prospects[{i}] custom variable {v['label']!r} exceeds "
                        f"{CUSTOM_VARIABLE_MAX_LEN} chars")
        body: Dict[str, Any] = {
            "prospects": prospects,
            "prospectListId": prospect_list_id,
            "origin": {"name": origin},
        }
        if campaign_id:
            body["campaignId"] = campaign_id
        for key, val in (
            ("canCreateDuplicates", can_create_duplicates),
            ("moveDuplicatesToOtherList", move_duplicates_to_other_list),
            ("shouldOverwriteCustomProfileData", should_overwrite_custom_profile_data),
            ("addExistingProspectInCampaign", add_existing_prospect_in_campaign),
        ):
            if val is not None:
                body[key] = bool(val)
        return body

    def add_prospects(
        self,
        prospects: List[Dict[str, Any]],
        prospect_list_id: str,
        *,
        origin: str = "oto",
        campaign_id: Optional[str] = None,
        can_create_duplicates: Optional[bool] = None,
        move_duplicates_to_other_list: Optional[bool] = None,
        should_overwrite_custom_profile_data: Optional[bool] = None,
        add_existing_prospect_in_campaign: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """`POST /prospects/addProspectFromIntegration` (legacy) — import prospects
        into `prospect_list_id`, optionally enrolling them in `campaign_id`.

        Each prospect: `{"url": "<linkedin profile url>", "customProfile": {...},
        "customVariables": [{"label", "value"}]}` — `customProfile` fields:
        firstName, lastName, occupation, email, region,
        company{name, linkedinUrl, website}, phoneNumbers[{type, number}],
        birthday{day, month}. `origin` is a pure label shown in the app as
        `API-<origin>` (make/zapier/n8n are rendered natively).

        Flags (all default false server-side; None = not sent):
        `can_create_duplicates` (needs the account's `import_duplicates`
        permission), `move_duplicates_to_other_list`,
        `should_overwrite_custom_profile_data` (else only fills blanks),
        `add_existing_prospect_in_campaign`.

        Per-item codes: `result[i].importCode` ∈ `IMPORT_CODES` and, with a
        campaign, `result[i].addToCampaignCode` ∈ `ADD_TO_CAMPAIGN_CODES`.

        Raises ValueError on an empty batch, a prospect without `url`, or a
        custom variable value over 1000 chars (the API would 200 with a
        per-item error code; failing early is cheaper).
        """
        body = self.build_add_prospects_body(
            prospects, prospect_list_id, origin=origin, campaign_id=campaign_id,
            can_create_duplicates=can_create_duplicates,
            move_duplicates_to_other_list=move_duplicates_to_other_list,
            should_overwrite_custom_profile_data=should_overwrite_custom_profile_data,
            add_existing_prospect_in_campaign=add_existing_prospect_in_campaign,
        )
        return self._request("POST", "/prospects/addProspectFromIntegration", json=body)
