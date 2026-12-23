"""Campaigns: reading them and their analytics, creating one, changing one, activating or pausing one."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .. import checks as c
from ..checks import uuid

#: Campaign status: 0 draft, 1 active, 2 paused, 3 completed, 4 running subsequences,
#: -1 accounts unhealthy, -2 bounce protect, -99 account suspended.
CAMPAIGN_STATUSES = (0, 1, 2, 3, 4, -1, -2, -99)
SORT_ORDERS = ("asc", "desc")
#: The settings a campaign takes beside its name, schedule, sequence and sending accounts: each is sent
#: as given, under its own key.
CAMPAIGN_SETTINGS = ("daily_limit", "email_gap", "random_wait_max", "text_only", "first_email_text_only",
                     "stop_on_reply", "stop_on_auto_reply", "stop_for_company", "link_tracking",
                     "open_tracking", "prioritize_new_leads", "insert_unsubscribe_header")


def _schedule(value: Any) -> Optional[dict]:
    """A campaign schedule: an object whose `schedules` is a non-empty list."""
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("schedules"), list) or not value["schedules"]:
        raise ValueError("`campaign_schedule` must be an object with a non-empty `schedules` list.")
    return value


def _sequences(value: Any) -> Optional[list]:
    """The sequence: Instantly reads only the first element, so exactly one, with at least one step,
    each step an email with at least one variant carrying a subject and a body."""
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 1 or not isinstance(value[0], dict):
        raise ValueError("`sequences` must be a list of exactly one sequence (Instantly reads only the first).")
    steps = value[0].get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValueError("`sequences[0].steps` must be a non-empty list.")
    for i, step in enumerate(steps):
        variants = step.get("variants") if isinstance(step, dict) else None
        if not isinstance(variants, list) or not variants or not all(
                isinstance(v, dict) and isinstance(v.get("subject"), str) and isinstance(v.get("body"), str)
                for v in variants):
            raise ValueError(f"`sequences[0].steps[{i}].variants` must list variants with a subject and a body.")
    return value


def _settings(values: Dict[str, Any]) -> Dict[str, Any]:
    for name in ("daily_limit", "email_gap", "random_wait_max"):
        value = values.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0):
            raise ValueError(f"`{name}` must be a number of at least 0.")
    return values


class _CampaignsMixin:
    def list_campaigns(self, *, search: Optional[str] = None, status: Optional[int] = None,
                       tag_ids: Optional[str] = None, limit: Optional[int] = None,
                       starting_after: Optional[str] = None) -> Any:
        """GET /campaigns — campaigns, one page (`next_starting_after` for the next)."""
        return self._get("/campaigns", {
            "search": c.text(search, "search"),
            "status": c.choice(status, "status", CAMPAIGN_STATUSES),
            "tag_ids": c.tag_ids(tag_ids),
            "limit": c.limit(limit),
            "starting_after": c.text(starting_after, "starting_after"),
        })

    def get_campaign(self, campaign_id: str) -> Any:
        """GET /campaigns/{id} — one campaign, sequences included."""
        return self._get(f"/campaigns/{uuid(campaign_id, 'campaign_id')}")

    def search_campaigns_by_lead(self, search: str, *, sort_column: Optional[str] = None,
                                 sort_order: Optional[str] = None) -> Any:
        """GET /campaigns/search-by-contact — the campaigns a lead (by email) is in."""
        return self._get("/campaigns/search-by-contact", {
            "search": c.email(search, "search"),
            "sort_column": c.choice(sort_column, "sort_column", ("timestamp_created", "name")),
            "sort_order": c.choice(sort_order, "sort_order", SORT_ORDERS),
        })

    def get_campaign_analytics(self, *, campaign_id: Optional[str] = None,
                               campaign_ids: Optional[List[str]] = None,
                               start_date: Optional[str] = None, end_date: Optional[str] = None,
                               exclude_total_leads_count: Optional[bool] = None) -> Any:
        """GET /campaigns/analytics — per-campaign totals (one, several, or all)."""
        c.not_both("campaign_id", campaign_id, "campaign_ids", campaign_ids)
        return self._get("/campaigns/analytics", {
            "id": c.optional_uuid(campaign_id, "campaign_id"),
            "ids": c.uuids(campaign_ids, "campaign_ids"),
            "start_date": c.text(start_date, "start_date"),
            "end_date": c.text(end_date, "end_date"),
            "exclude_total_leads_count": exclude_total_leads_count,
        })

    def get_campaign_analytics_overview(self, *, campaign_id: Optional[str] = None,
                                        campaign_ids: Optional[List[str]] = None,
                                        start_date: Optional[str] = None,
                                        end_date: Optional[str] = None,
                                        campaign_status: Optional[int] = None,
                                        expand_crm_events: Optional[bool] = None) -> Any:
        """GET /campaigns/analytics/overview — the totals summed over the campaigns."""
        c.not_both("campaign_id", campaign_id, "campaign_ids", campaign_ids)
        return self._get("/campaigns/analytics/overview", {
            "id": c.optional_uuid(campaign_id, "campaign_id"),
            "ids": c.uuids(campaign_ids, "campaign_ids"),
            "start_date": c.text(start_date, "start_date"),
            "end_date": c.text(end_date, "end_date"),
            "campaign_status": c.choice(campaign_status, "campaign_status", CAMPAIGN_STATUSES),
            "expand_crm_events": expand_crm_events,
        })

    def get_campaign_daily_analytics(self, *, campaign_id: Optional[str] = None,
                                     start_date: Optional[str] = None,
                                     end_date: Optional[str] = None,
                                     campaign_status: Optional[int] = None) -> Any:
        """GET /campaigns/analytics/daily — day by day."""
        return self._get("/campaigns/analytics/daily", {
            "campaign_id": c.optional_uuid(campaign_id, "campaign_id"),
            "start_date": c.text(start_date, "start_date"),
            "end_date": c.text(end_date, "end_date"),
            "campaign_status": c.choice(campaign_status, "campaign_status", CAMPAIGN_STATUSES),
        })

    def get_campaign_steps_analytics(self, *, campaign_id: Optional[str] = None,
                                     start_date: Optional[str] = None,
                                     end_date: Optional[str] = None,
                                     include_opportunities_count: Optional[bool] = None) -> Any:
        """GET /campaigns/analytics/steps — step by step and variant by variant."""
        return self._get("/campaigns/analytics/steps", {
            "campaign_id": c.optional_uuid(campaign_id, "campaign_id"),
            "start_date": c.text(start_date, "start_date"),
            "end_date": c.text(end_date, "end_date"),
            "include_opportunities_count": include_opportunities_count,
        })

    def activate_campaign(self, campaign_id: str) -> Any:
        """POST /campaigns/{id}/activate — the campaign starts (or resumes) sending. No body."""
        return self._send("POST", f"/campaigns/{uuid(campaign_id, 'campaign_id')}/activate")

    def pause_campaign(self, campaign_id: str) -> Any:
        """POST /campaigns/{id}/pause — the campaign stops sending. No body."""
        return self._send("POST", f"/campaigns/{uuid(campaign_id, 'campaign_id')}/pause")

    def create_campaign(self, name: str, campaign_schedule: dict, *, sequences: Optional[list] = None,
                        email_list: Optional[List[str]] = None, daily_limit: Optional[float] = None,
                        email_gap: Optional[float] = None, random_wait_max: Optional[float] = None,
                        text_only: Optional[bool] = None, first_email_text_only: Optional[bool] = None,
                        stop_on_reply: Optional[bool] = None, stop_on_auto_reply: Optional[bool] = None,
                        stop_for_company: Optional[bool] = None, link_tracking: Optional[bool] = None,
                        open_tracking: Optional[bool] = None, prioritize_new_leads: Optional[bool] = None,
                        insert_unsubscribe_header: Optional[bool] = None) -> Any:
        """POST /campaigns — a new campaign, not launched: it emails nobody until leads are added and
        `activate_campaign` starts it."""
        if campaign_schedule is None:
            raise ValueError("`campaign_schedule` is required.")
        body = c.present({
            "name": c.required_text(name, "name"),
            "campaign_schedule": _schedule(campaign_schedule),
            "sequences": _sequences(sequences),
            "email_list": c.emails(email_list, "email_list"),
            **_settings({
                "daily_limit": daily_limit, "email_gap": email_gap, "random_wait_max": random_wait_max,
                "text_only": text_only, "first_email_text_only": first_email_text_only,
                "stop_on_reply": stop_on_reply, "stop_on_auto_reply": stop_on_auto_reply,
                "stop_for_company": stop_for_company, "link_tracking": link_tracking,
                "open_tracking": open_tracking, "prioritize_new_leads": prioritize_new_leads,
                "insert_unsubscribe_header": insert_unsubscribe_header,
            }),
        })
        return self._send("POST", "/campaigns", body)

    def update_campaign(self, campaign_id: str, *, name: Optional[str] = None,
                        campaign_schedule: Optional[dict] = None, sequences: Optional[list] = None,
                        email_list: Optional[List[str]] = None, daily_limit: Optional[float] = None,
                        email_gap: Optional[float] = None, random_wait_max: Optional[float] = None,
                        text_only: Optional[bool] = None, first_email_text_only: Optional[bool] = None,
                        stop_on_reply: Optional[bool] = None, stop_on_auto_reply: Optional[bool] = None,
                        stop_for_company: Optional[bool] = None, link_tracking: Optional[bool] = None,
                        open_tracking: Optional[bool] = None, prioritize_new_leads: Optional[bool] = None,
                        insert_unsubscribe_header: Optional[bool] = None,
                        skip_lead_reactivation: Optional[bool] = None) -> Any:
        """PATCH /campaigns/{id} — the given fields of one campaign; the others are kept."""
        body = c.present({
            "name": c.text(name, "name"),
            "campaign_schedule": _schedule(campaign_schedule),
            "sequences": _sequences(sequences),
            "email_list": c.emails(email_list, "email_list"),
            **_settings({
                "daily_limit": daily_limit, "email_gap": email_gap, "random_wait_max": random_wait_max,
                "text_only": text_only, "first_email_text_only": first_email_text_only,
                "stop_on_reply": stop_on_reply, "stop_on_auto_reply": stop_on_auto_reply,
                "stop_for_company": stop_for_company, "link_tracking": link_tracking,
                "open_tracking": open_tracking, "prioritize_new_leads": prioritize_new_leads,
                "insert_unsubscribe_header": insert_unsubscribe_header,
            }),
            "skip_lead_reactivation": skip_lead_reactivation,
        })
        if not body:
            raise ValueError("Give at least one field to change.")
        return self._send("PATCH", f"/campaigns/{uuid(campaign_id, 'campaign_id')}", body)
