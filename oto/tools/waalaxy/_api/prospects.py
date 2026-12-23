"""Prospect lists, prospects and their custom variables (`/v1`).

A mixin composed into `WaalaxyClient`, which provides the transport (`_request`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import checks as c

_PROSPECT_FIELDS = ("firstName", "lastName", "email", "company", "occupation")


class ProspectsMixin:

    # --- prospect lists -----------------------------------------------------

    def list_prospect_lists_page(self, *, offset: Optional[int] = None,
                                 limit: Optional[int] = None, search: Optional[str] = None,
                                 sort: Optional[str] = None) -> Any:
        """`GET /v1/prospect-lists` — one page of lists, the do-not-contact one
        included: `{items: [{id, name, totalProspects, doNotContact, iconColor?}],
        hasMore, total?}`."""
        return self._request("GET", "/v1/prospect-lists", params={
            **c.page(offset, limit), "search": search,
            "sort": c.choice(sort, "sort", c.LIST_SORTS)})

    def get_prospect_list(self, prospect_list_id: str) -> Any:
        """`GET /v1/prospect-lists/{id}` — one list."""
        return self._request("GET", f"/v1/prospect-lists/{c.object_id(prospect_list_id, 'prospect_list_id')}")

    def create_prospect_list(self, name: str, *, icon_color: Optional[str] = None) -> Any:
        """`POST /v1/prospect-lists` — an empty list (409 `NAME_TAKEN` on a used name)."""
        return self._request("POST", "/v1/prospect-lists",
                             json=c.compact({"name": c.required(name, "name"),
                                             "iconColor": icon_color}))

    def update_prospect_list(self, prospect_list_id: str, *, name: Optional[str] = None,
                             icon_color: Optional[str] = None) -> Any:
        """`PUT /v1/prospect-lists/{id}` — rename and/or recolor (not the
        do-not-contact list)."""
        body = c.compact({"name": name, "iconColor": icon_color})
        if not body:
            raise ValueError("give name or icon_color")
        return self._request("PUT", f"/v1/prospect-lists/{c.object_id(prospect_list_id, 'prospect_list_id')}",
                             json=body)

    def delete_prospect_list(self, prospect_list_id: str) -> Any:
        """`DELETE /v1/prospect-lists/{id}` — delete a list WITH all its prospects
        (they leave their campaigns; only Waalaxy support restores, within 14 days).
        Refused while an import fills it, and for the do-not-contact list."""
        return self._request("DELETE",
                             f"/v1/prospect-lists/{c.object_id(prospect_list_id, 'prospect_list_id')}")

    # --- prospects: read ----------------------------------------------------

    def search_prospects(self, *, prospect_list_id: Optional[str] = None,
                         search: Optional[str] = None,
                         filters: Optional[Dict[str, Any]] = None,
                         sort: Optional[Dict[str, str]] = None,
                         offset: Optional[int] = None, limit: Optional[int] = None) -> Any:
        """`POST /v1/prospects/search` — prospects of one list (or of every list but
        the do-not-contact one) by text and `filters`: `state[]`,
        `connectionStatus[]` (connected, pending, not_connected, unknown), `email[]`
        (has_email, has_linkedin_email, has_no_linkedin_email, has_pro_email,
        has_no_pro_email), `inCampaign`, `importedFrom`/`importedTo` (date-time),
        `tagIds`/`company`/`job`/`location`/`country` as `{include?, exclude?}` (values
        from `list_prospect_filter_options`). `sort`: `{by, order}`. Answers
        `{items: [{id, prospectListId, firstName, lastName, headline, occupation,
        company, location, country, linkedinUrl, email, connectionStatus,
        prospectionState, inCampaign, tags, customVariables, importedAt}], hasMore,
        total?}`."""
        return self._request("POST", "/v1/prospects/search", json=c.compact({
            "prospectListId": c.optional_id(prospect_list_id, "prospect_list_id"),
            "search": search, "filters": filters,
            "sort": sort, **c.page(offset, limit)}))

    def list_prospect_filter_options(self, filter: str, *,
                                     prospect_list_id: Optional[str] = None,
                                     search: Optional[str] = None,
                                     offset: Optional[int] = None,
                                     limit: Optional[int] = None) -> Any:
        """`GET /v1/prospects/filter-options` — the values a search filter can take
        (`tags`, `company`, `job`, `location`, `country`): `{items: [{value, label}],
        hasMore}`."""
        c.choice(c.required(filter, "filter"), "filter", c.FILTERS)
        return self._request("GET", "/v1/prospects/filter-options", params={
            "filter": filter, "search": search,
            "prospectListId": c.optional_id(prospect_list_id, "prospect_list_id"),
            **c.page(offset, limit)})

    def get_prospect(self, prospect_id: str) -> Any:
        """`GET /v1/prospects/{id}` — one prospect (same shape as a search item)."""
        return self._request("GET", f"/v1/prospects/{c.object_id(prospect_id, 'prospect_id')}")

    def list_custom_variables(self) -> Any:
        """`GET /v1/custom-variables` — `{items: [{key, label}]}`."""
        return self._request("GET", "/v1/custom-variables")

    def get_prospect_email_search(self, prospect_id: str) -> Any:
        """`GET /v1/prospects/{id}/find-email` — `{prospectId, status, email?}`, status
        ∈ not_started, searching, waiting_credits, email_found, email_not_found, failed."""
        return self._request("GET", f"/v1/prospects/{c.object_id(prospect_id, 'prospect_id')}/find-email")

    # --- prospects: write ---------------------------------------------------

    def update_prospect(self, prospect_id: str, fields: Dict[str, Any]) -> Any:
        """`PUT /v1/prospects/{id}` — override the details Waalaxy shows and uses in
        messages (firstName, lastName, headline, occupation, company, email,
        location); a field left out is unchanged, `None` removes the override. The
        LinkedIn profile itself never changes."""
        allowed = {"firstName", "lastName", "headline", "occupation", "company", "email",
                   "location"}
        if not fields:
            raise ValueError("fields must name at least one detail to change")
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown prospect fields {sorted(unknown)}; allowed: "
                             f"{sorted(allowed)}")
        return self._request("PUT", f"/v1/prospects/{c.object_id(prospect_id, 'prospect_id')}",
                             json=fields)

    def set_prospect_state(self, prospect_id: str, state: str) -> Any:
        """`PUT /v1/prospects/{id}/state` — replied, interested, not_interested,
        later_interested, finalized, or `none` to clear it."""
        c.choice(c.required(state, "state"), "state", c.PROSPECTION_STATES)
        return self._request("PUT", f"/v1/prospects/{c.object_id(prospect_id, 'prospect_id')}/state",
                             json={"state": state})

    def create_custom_variable(self, label: str) -> Any:
        """`POST /v1/custom-variables` — `{key, label}`; the key is the label's letters
        and digits in lower case."""
        return self._request("POST", "/v1/custom-variables",
                             json={"label": c.required(label, "label")})

    def set_prospect_custom_variable(self, prospect_id: str, key: str, value: str) -> Any:
        """`PUT /v1/prospects/{id}/custom-variables/{key}` — value ≤ 1000 chars."""
        if value is None or len(str(value)) > c.CUSTOM_VARIABLE_MAX_LEN:
            raise ValueError(f"value is required and at most {c.CUSTOM_VARIABLE_MAX_LEN} chars")
        return self._request(
            "PUT", f"/v1/prospects/{c.object_id(prospect_id, 'prospect_id')}"
                   f"/custom-variables/{c.short_key(key, 'key')}", json={"value": str(value)})

    @staticmethod
    def build_move_body(from_prospect_list_id: str, to_prospect_list_id: str,
                        prospect_ids: List[str]) -> Dict[str, Any]:
        return {"fromProspectListId": c.object_id(from_prospect_list_id, "from_prospect_list_id"),
                "toProspectListId": c.object_id(to_prospect_list_id, "to_prospect_list_id"),
                "prospectIds": c.ids(prospect_ids, "prospect_ids")}

    def move_prospects(self, from_prospect_list_id: str, to_prospect_list_id: str,
                       prospect_ids: List[str]) -> Any:
        """`POST /v1/prospects/move` — `{movedCount, complete}`; a full target list
        takes only part of them. Campaigns keep working on moved prospects."""
        return self._request("POST", "/v1/prospects/move", json=self.build_move_body(
            from_prospect_list_id, to_prospect_list_id, prospect_ids))

    @staticmethod
    def build_do_not_contact_body(prospect_list_id: str, prospect_ids: List[str],
                                  prospects_in_campaign: str) -> Dict[str, Any]:
        c.choice(c.required(prospects_in_campaign, "prospects_in_campaign"),
                 "prospects_in_campaign", c.IN_CAMPAIGN_DNC)
        return {"prospectListId": c.object_id(prospect_list_id, "prospect_list_id"),
                "prospectIds": c.ids(prospect_ids, "prospect_ids"),
                "prospectsInCampaign": prospects_in_campaign}

    def mark_prospects_do_not_contact(self, prospect_list_id: str, prospect_ids: List[str],
                                      prospects_in_campaign: str) -> Any:
        """`POST /v1/prospects/do-not-contact` — move prospects to the do-not-contact
        list. `prospects_in_campaign`: `remove_from_campaign` or `skip` (no default:
        it is the user's choice). `{movedCount, skippedInCampaignCount}`."""
        return self._request("POST", "/v1/prospects/do-not-contact",
                             json=self.build_do_not_contact_body(
                                 prospect_list_id, prospect_ids, prospects_in_campaign))

    @staticmethod
    def build_delete_prospects_body(prospect_list_id: str, prospect_ids: List[str],
                                    prospects_in_campaign: str) -> Dict[str, Any]:
        c.choice(c.required(prospects_in_campaign, "prospects_in_campaign"),
                 "prospects_in_campaign", c.IN_CAMPAIGN_DELETE)
        return {"prospectListId": c.object_id(prospect_list_id, "prospect_list_id"),
                "prospectIds": c.ids(prospect_ids, "prospect_ids"),
                "prospectsInCampaign": prospects_in_campaign}

    def delete_prospects(self, prospect_list_id: str, prospect_ids: List[str],
                         prospects_in_campaign: str) -> Any:
        """`POST /v1/prospects/delete` — delete prospects of a list (only Waalaxy
        support restores, within 14 days). `prospects_in_campaign`: `delete` or
        `skip` (no default). `{deletedCount}`."""
        return self._request("POST", "/v1/prospects/delete",
                             json=self.build_delete_prospects_body(
                                 prospect_list_id, prospect_ids, prospects_in_campaign))

    @staticmethod
    def build_import_by_url_body(prospects: List[Dict[str, Any]], prospect_list_id: str, *,
                                 campaign_id: Optional[str] = None,
                                 allow_duplicates: Optional[bool] = None,
                                 move_duplicates: Optional[bool] = None,
                                 integration_name: Optional[str] = None) -> Dict[str, Any]:
        """Pure: the exact body of `import_prospects_by_url` (shared with a dry run)."""
        if not prospects:
            raise ValueError("prospects must contain at least one prospect")
        if len(prospects) > c.MAX_IMPORT_BY_URL:
            raise ValueError(f"at most {c.MAX_IMPORT_BY_URL} prospects per call "
                             f"(got {len(prospects)})")
        prospect_list_id = c.object_id(prospect_list_id, "prospect_list_id")
        allowed = set(_PROSPECT_FIELDS) | {"linkedinUrl", "customVariables"}
        for i, p in enumerate(prospects):
            if not isinstance(p, dict) or not p.get("linkedinUrl"):
                raise ValueError(f"prospects[{i}] must have a LinkedIn profile `linkedinUrl`")
            unknown = set(p) - allowed
            if unknown:
                raise ValueError(f"prospects[{i}]: unknown fields {sorted(unknown)}; "
                                 f"allowed: {sorted(allowed)}")
            cvs = p.get("customVariables") or []
            if len(cvs) > c.MAX_CUSTOM_VARIABLES:
                raise ValueError(f"prospects[{i}]: at most {c.MAX_CUSTOM_VARIABLES} custom variables")
            for v in cvs:
                if not isinstance(v, dict) or "label" not in v or "value" not in v:
                    raise ValueError(f"prospects[{i}].customVariables items need `label` and `value`")
                if len(str(v["value"])) > c.CUSTOM_VARIABLE_MAX_LEN:
                    raise ValueError(f"prospects[{i}] custom variable {v['label']!r} exceeds "
                                     f"{c.CUSTOM_VARIABLE_MAX_LEN} chars")
        return c.compact({"prospects": prospects, "prospectListId": prospect_list_id,
                          "campaignId": c.optional_id(campaign_id, "campaign_id"),
                          "allowDuplicates": None if allow_duplicates is None else bool(allow_duplicates),
                          "moveDuplicates": None if move_duplicates is None else bool(move_duplicates),
                          "integrationName": integration_name or None})

    def import_prospects_by_url(self, prospects: List[Dict[str, Any]], prospect_list_id: str, *,
                                campaign_id: Optional[str] = None,
                                allow_duplicates: Optional[bool] = None,
                                move_duplicates: Optional[bool] = None,
                                integration_name: Optional[str] = None) -> Any:
        """`POST /v1/prospects/import-by-url` — add ≤ 100 LinkedIn profiles to a list,
        optionally to a running/paused campaign. Each prospect: `linkedinUrl`
        (required), firstName, lastName, email, company, occupation,
        customVariables ≤ 20 × `{label, value ≤ 1000}`. Answers 200 `{results:
        [{linkedinUrl, prospectId?, importStatus, campaignStatus?, message?}]}` even
        when items failed: read each `importStatus`."""
        return self._request("POST", "/v1/prospects/import-by-url",
                             json=self.build_import_by_url_body(
                                 prospects, prospect_list_id, campaign_id=campaign_id,
                                 allow_duplicates=allow_duplicates,
                                 move_duplicates=move_duplicates,
                                 integration_name=integration_name))

    def find_prospect_email(self, prospect_id: str) -> Any:
        """`POST /v1/prospects/{id}/find-email` — start the email finder (1 credit of the
        team, given back when nothing is found; 409 `NO_CREDITS_LEFT`). Runs in the
        background: 202 `{prospectId, status, email?}`; poll
        `get_prospect_email_search`. 20/min, 300/day."""
        return self._request("POST", f"/v1/prospects/{c.object_id(prospect_id, 'prospect_id')}/find-email")
