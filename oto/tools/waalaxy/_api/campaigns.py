"""Connection, campaigns, the sequence templates they run, and statistics (`/v1`).

A mixin composed into `WaalaxyClient`, which provides the transport (`_request`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

from . import checks as c


class CampaignsMixin:

    # --- connection ---------------------------------------------------------

    def get_connection(self) -> Any:
        """`GET /v1/connection` — `{ok: true, userId, canWrite}`; `canWrite` is false
        for a read-only key (its writes answer 403 `FORBIDDEN`)."""
        return self._request("GET", "/v1/connection")

    # --- sequence templates -------------------------------------------------

    def list_sequence_templates(self, *, offset: Optional[int] = None,
                                limit: Optional[int] = None,
                                search: Optional[str] = None) -> Any:
        """`GET /v1/sequence-templates` — the sequences a campaign can run:
        `{items: [{id, name, description?, steps: [{id, type, needs, delay?}]}], hasMore}`.
        Each step's `needs` says what `create_campaign` must give it
        (`message_template`, `optional_message_template`, `email_account`,
        `optional_signature`)."""
        return self._request("GET", "/v1/sequence-templates",
                             params={**c.page(offset, limit), "search": search})

    # --- campaigns ----------------------------------------------------------

    def list_campaigns_page(self, *, offset: Optional[int] = None, limit: Optional[int] = None,
                            state: Union[None, str, List[str]] = None,
                            search: Optional[str] = None) -> Any:
        """`GET /v1/campaigns` — one page of campaigns, newest first, drafts left out:
        `{items: [{id, name, state, sequenceName?, activeProspectsCount?, frozen,
        createdAt?}], hasMore, total?}`. `state` (one or several of running, paused,
        archived) defaults upstream to running + paused."""
        states = [state] if isinstance(state, str) else state
        for s in states or ():
            c.choice(s, "state", c.CAMPAIGN_STATES)
        return self._request("GET", "/v1/campaigns",
                             params={**c.page(offset, limit), "state": states or None,
                                     "search": search})

    def get_campaign(self, campaign_id: str) -> Any:
        """`GET /v1/campaigns/{id}` — state, prospects by status overall and per step."""
        return self._request("GET", f"/v1/campaigns/{c.object_id(campaign_id, 'campaign_id')}")

    def list_campaign_prospects(self, campaign_id: str, *, offset: Optional[int] = None,
                                limit: Optional[int] = None, step_id: Optional[str] = None,
                                status: Optional[str] = None) -> Any:
        """`GET /v1/campaigns/{id}/prospects` — where each prospect stands:
        `{items: [{prospectId, firstName?, lastName?, status, currentStepId?,
        currentStepProgress?, currentStepDoneAt?}], hasMore, total?}`. `status` is one
        of the keys of `get_campaign`'s `prospectsByStatus`."""
        return self._request(
            "GET", f"/v1/campaigns/{c.object_id(campaign_id, 'campaign_id')}/prospects",
            params={**c.page(offset, limit), "stepId": step_id, "status": status})

    @staticmethod
    def build_create_campaign_body(name: str, sequence_template_id: str,
                                   steps: List[Dict[str, Any]], *,
                                   prospect_list_id: Optional[str] = None,
                                   prospect_ids: Optional[List[str]] = None,
                                   color: Optional[str] = None) -> Dict[str, Any]:
        """Pure: the exact body of `create_campaign` (shared with a dry run)."""
        c.required(name, "name")
        sequence_template_id = c.object_id(sequence_template_id, "sequence_template_id")
        prospect_list_id = c.optional_id(prospect_list_id, "prospect_list_id")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 50:
            raise ValueError("steps must list 1 to 50 {stepId, messageTemplateId?, "
                             "emailAccountId?, signatureId?, delay?}")
        for i, s in enumerate(steps):
            if not isinstance(s, dict) or not s.get("stepId"):
                raise ValueError(f"steps[{i}] needs a `stepId` (from the sequence template)")
        if prospect_ids is not None:
            prospect_ids = c.ids(prospect_ids, "prospect_ids")
            if not prospect_list_id:
                raise ValueError("prospect_ids need their prospect_list_id")
        return c.compact({"name": name, "color": color,
                          "sequenceTemplateId": sequence_template_id, "steps": steps,
                          "prospectListId": prospect_list_id, "prospectIds": prospect_ids})

    def create_campaign(self, name: str, sequence_template_id: str,
                        steps: List[Dict[str, Any]], *,
                        prospect_list_id: Optional[str] = None,
                        prospect_ids: Optional[List[str]] = None,
                        color: Optional[str] = None) -> Any:
        """`POST /v1/campaigns` — create a campaign AND launch it at once: its LinkedIn
        and email actions start within the working settings. `steps`: one entry per
        step that sends something (`stepId` from `list_sequence_templates`, its
        `messageTemplateId`, `emailAccountId` for an email step, optional `signatureId`
        and `delay` 0–365). `prospect_list_id` alone enrols the whole list,
        `prospect_ids` (≤ 1000, all in that list) only those. 20 campaigns a day."""
        return self._request("POST", "/v1/campaigns", json=self.build_create_campaign_body(
            name, sequence_template_id, steps, prospect_list_id=prospect_list_id,
            prospect_ids=prospect_ids, color=color))

    def rename_campaign(self, campaign_id: str, name: str) -> Any:
        """`PUT /v1/campaigns/{id}` — rename a running or paused campaign."""
        return self._request("PUT", f"/v1/campaigns/{c.object_id(campaign_id, 'campaign_id')}",
                             json={"name": c.required(name, "name")})

    def pause_campaign(self, campaign_id: str) -> Any:
        """`POST /v1/campaigns/{id}/pause` — 202 `{campaignId, requestedState}`."""
        return self._request("POST",
                             f"/v1/campaigns/{c.object_id(campaign_id, 'campaign_id')}/pause")

    def resume_campaign(self, campaign_id: str) -> Any:
        """`POST /v1/campaigns/{id}/resume` — 202 `{campaignId, requestedState}`."""
        return self._request("POST",
                             f"/v1/campaigns/{c.object_id(campaign_id, 'campaign_id')}/resume")

    def archive_campaign(self, campaign_id: str) -> Any:
        """`POST /v1/campaigns/{id}/archive` — stop a campaign FOR GOOD: its prospects
        leave it, pending actions are cancelled, it can never be resumed."""
        return self._request("POST",
                             f"/v1/campaigns/{c.object_id(campaign_id, 'campaign_id')}/archive")

    def add_prospects_to_campaign(self, campaign_id: str, prospect_list_id: str,
                                  prospect_ids: List[str]) -> Any:
        """`POST /v1/campaigns/{id}/prospects` — start the sequence for prospects
        (≤ 1000) of ONE list (all must be in it, else nothing is added):
        `{addedCount, alreadyInCampaignCount, refusedCount}`."""
        return self._request(
            "POST", f"/v1/campaigns/{c.object_id(campaign_id, 'campaign_id')}/prospects",
            json={"prospectListId": c.object_id(prospect_list_id, "prospect_list_id"),
                  "prospectIds": c.ids(prospect_ids, "prospect_ids")})

    def update_campaign_step(self, campaign_id: str, step_id: str, *,
                             message_template_id: Optional[str] = None,
                             email_account_id: Optional[str] = None,
                             delay: Optional[int] = None) -> Any:
        """`PUT /v1/campaigns/{id}/steps/{stepId}` — change what one step does from now
        on (its template, email account, or a wait step's delay 0–365 days)."""
        body = c.compact({
            "messageTemplateId": c.optional_id(message_template_id, "message_template_id"),
            "emailAccountId": c.optional_id(email_account_id, "email_account_id"),
            "delay": delay})
        if not body:
            raise ValueError("give message_template_id, email_account_id or delay")
        return self._request(
            "PUT", f"/v1/campaigns/{c.object_id(campaign_id, 'campaign_id')}"
                   f"/steps/{c.short_key(step_id, 'step_id')}", json=body)

    # --- statistics ---------------------------------------------------------

    def get_stats(self, date_from: str, *, date_to: Optional[str] = None,
                  campaign_ids: Optional[List[str]] = None,
                  timezone: Optional[str] = None) -> Any:
        """`GET /v1/stats` — the dashboard totals and rates over a period (dates
        `YYYY-MM-DD`): `{linkedin: {invitationsSent, invitationsAccepted,
        acceptanceRate, prospectsReached, prospectsReplied, replyRate}, email: {sent,
        delivered, bounced, opened, …Rate, prospectsReplied…}, emailFinder: {…}}`.
        `campaign_ids` (1–100) narrows to those campaigns."""
        if campaign_ids is not None:
            campaign_ids = c.ids(campaign_ids, "campaign_ids", maximum=100)
        return self._request("GET", "/v1/stats", params={
            "from": c.required(date_from, "date_from"), "to": date_to,
            "campaignIds": campaign_ids, "timezone": timezone})

    def get_daily_action_stats(self, action_type: str, date_from: str, *,
                               date_to: Optional[str] = None,
                               campaign_ids: Optional[List[str]] = None) -> Any:
        """`GET /v1/stats/daily` — one action type day by day (UTC days):
        `{actionType, days: [{date, sent?, accepted?, replied?, visited?, followed?,
        searched?, found?}]}`; days without activity are left out."""
        c.choice(c.required(action_type, "action_type"), "action_type", c.DAILY_ACTIONS)
        if campaign_ids is not None:
            campaign_ids = c.ids(campaign_ids, "campaign_ids", maximum=100)
        return self._request("GET", "/v1/stats/daily", params={
            "actionType": action_type, "from": c.required(date_from, "date_from"),
            "to": date_to, "campaignIds": campaign_ids})
