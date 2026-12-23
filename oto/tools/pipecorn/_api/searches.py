"""The account's searches: the index, the status of their leads, their deletion.

- **`list_searches`** (`GET /searches`) — the searches of the key's account (of its whole workspace with a
  workspace key), newest first, a page at a time [{id, name, leads_count, created_at}] with `pagination`
  {page, per_page, total_count, has_more, next_cursor}. Only the enriched ones unless `enriched=False`. Free.
- **`update_search_lead_status`** (`PATCH /searches/{id}/leads/status`) — marks leads of a search
  `qualified` or `disqualified` by their `lead.id` (1 to 1000); disqualifying replaces their rejection
  reason, qualifying clears it. No credit, no quota. Answers {search_id, status, rejection_reasons, updated,
  unknown_lead_ids}.
- **`delete_search`** (`DELETE /searches/{id}`) — deletes a search and its tasks for good. No credit.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ._common import page_query, uuid

#: What a lead of a search may be marked.
LEAD_STATUSES = ("qualified", "disqualified")
#: The most leads one status update carries.
LEAD_STATUS_MAX = 1000


class SearchesMixin:
    """The account's searches: index, lead status, deletion."""

    def list_searches(self, *, enriched: Optional[bool] = None, page: Optional[int] = None,
                      per_page: Optional[int] = None, cursor: Optional[str] = None) -> Dict[str, Any]:
        """`GET /searches` — the account's searches, newest first: {searches: [{id, name, leads_count,
        created_at}], pagination: {page, per_page, total_count, has_more, next_cursor}}. Only the enriched
        searches unless `enriched=False`. `per_page` at most 500 (100 by default); pass
        `pagination.next_cursor` as `cursor` for the next page. Free."""
        if enriched is not None and not isinstance(enriched, bool):
            raise ValueError(f"`enriched` must be true or false; got {enriched!r}.")
        first = [("enriched", enriched)] if enriched is not None else []
        return self._call("GET", f"{self.BASE_URL}/searches" + page_query(page, per_page, cursor, first))

    def update_search_lead_status(self, search_id: str, *, lead_ids: List[str], status: str,
                                  reason: Optional[str] = None) -> Dict[str, Any]:
        """`PATCH /searches/{search_id}/leads/status` — mark leads of a search (`lead_ids`, the `lead.id`
        `get_search` returns, 1 to 1000) `qualified` or `disqualified`. `reason`: why they are disqualified
        (Pipecorn's default `Manually disqualified`), ignored when qualifying. Disqualifying replaces their
        rejection reason; qualifying clears it. No credit. Answers {search_id, status, rejection_reasons,
        updated, unknown_lead_ids}."""
        ident = uuid("search_id", search_id)
        if isinstance(lead_ids, str) or not isinstance(lead_ids, (list, tuple)) \
                or not 1 <= len(lead_ids) <= LEAD_STATUS_MAX:
            raise ValueError(f"`lead_ids` must list 1 to {LEAD_STATUS_MAX} lead ids.")
        ids = list(dict.fromkeys(uuid("lead_ids", i) for i in lead_ids))
        if status not in LEAD_STATUSES:
            raise ValueError(f"`status` must be one of {', '.join(LEAD_STATUSES)}; got {status!r}.")
        body: Dict[str, Any] = {"lead_ids": ids, "status": status}
        if reason is not None:
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError("`reason` must be a non-empty text.")
            body["reason"] = reason.strip()
        return self._call("PATCH", f"{self.BASE_URL}/searches/{ident}/leads/status", json=body)

    def delete_search(self, search_id: str) -> Dict[str, Any]:
        """`DELETE /searches/{search_id}` — delete a search and its tasks, for good. {message}."""
        return self._call("DELETE", f"{self.BASE_URL}/searches/{uuid('search_id', search_id)}")
