"""Message templates, email sending (accounts, signatures), cloud imports, working
settings and billing (`/v1`).

A mixin composed into `WaalaxyClient`, which provides the transport (`_request`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import checks as c


class MiscMixin:

    # --- message templates --------------------------------------------------

    def list_message_templates(self, type: str, *, offset: Optional[int] = None,
                               limit: Optional[int] = None,
                               search: Optional[str] = None) -> Any:
        """`GET /v1/message-templates` — templates of one `type`: `message` (LinkedIn
        message), `connect` (invitation note) or `email`, newest first."""
        c.choice(c.required(type, "type"), "type", c.TEMPLATE_TYPES)
        return self._request("GET", "/v1/message-templates",
                             params={"type": type, "search": search, **c.page(offset, limit)})

    def get_message_template(self, message_template_id: str) -> Any:
        """`GET /v1/message-templates/{id}` — one template with text and attachments."""
        return self._request(
            "GET", f"/v1/message-templates/{c.object_id(message_template_id, 'message_template_id')}")

    def create_message_template(self, template: Dict[str, Any]) -> Any:
        """`POST /v1/message-templates` — `template` is one of
        `{type: "message", name ≤ 50, text? ≤ 8000, attachments?}`,
        `{type: "connect", name, note ≤ 300}`,
        `{type: "email", name, subject ≤ 78, body ≤ 8000 (HTML), attachments?}`;
        attachments ≤ 4 × `{fileName, mediaType, dataBase64}`."""
        if not isinstance(template, dict):
            raise ValueError("template must be an object")
        c.choice(c.required(template.get("type"), "template.type"), "template.type",
                 c.TEMPLATE_TYPES)
        c.required(template.get("name"), "template.name")
        return self._request("POST", "/v1/message-templates", json=template)

    def update_message_template(self, message_template_id: str,
                                changes: Dict[str, Any]) -> Any:
        """`PUT /v1/message-templates/{id}` — send only what changes; `type` must be
        the template's type. Files: `addAttachments`, `removeAttachmentIds`."""
        if not isinstance(changes, dict):
            raise ValueError("changes must be an object")
        c.choice(c.required(changes.get("type"), "changes.type"), "changes.type",
                 c.TEMPLATE_TYPES)
        return self._request(
            "PUT", f"/v1/message-templates/{c.object_id(message_template_id, 'message_template_id')}",
            json=changes)

    def delete_message_template(self, message_template_id: str) -> Any:
        """`DELETE /v1/message-templates/{id}` — for good; 409 `TEMPLATE_IN_USE` while
        a running, paused or draft campaign uses it."""
        return self._request(
            "DELETE", f"/v1/message-templates/{c.object_id(message_template_id, 'message_template_id')}")

    # --- email sending ------------------------------------------------------

    def list_email_accounts(self, *, offset: Optional[int] = None,
                            limit: Optional[int] = None) -> Any:
        """`GET /v1/email-accounts` — `{items: [{id, email, displayName?, provider,
        connected}], hasMore}`."""
        return self._request("GET", "/v1/email-accounts", params=c.page(offset, limit))

    def list_email_signatures(self, *, offset: Optional[int] = None,
                              limit: Optional[int] = None) -> Any:
        """`GET /v1/email-signatures` — `{items: [{id, name, isDefault}], hasMore}`."""
        return self._request("GET", "/v1/email-signatures", params=c.page(offset, limit))

    # --- cloud imports ------------------------------------------------------

    @staticmethod
    def build_import_body(kind: str, url: str, prospect_list_id: str, *,
                          quantity: Optional[int] = None, campaign_id: Optional[str] = None,
                          can_create_duplicates: Optional[bool] = None,
                          move_duplicates_to_other_list: Optional[bool] = None) -> Dict[str, Any]:
        """Pure: the exact body of `start_prospect_import` (shared with a dry run)."""
        c.choice(c.required(kind, "kind"), "kind", c.IMPORT_KINDS)
        if kind == "linkedin_profile":
            if quantity not in (None, 1):
                raise ValueError("a linkedin_profile import takes quantity 1")
        elif not isinstance(quantity, int) or not 1 <= quantity <= 1000:
            raise ValueError(f"a {kind} import needs quantity from 1 to 1000")
        return c.compact({
            "kind": kind, "url": c.required(url, "url"), "quantity": quantity,
            "prospectListId": c.object_id(prospect_list_id, "prospect_list_id"),
            "campaignId": c.optional_id(campaign_id, "campaign_id"),
            "canCreateDuplicates": can_create_duplicates,
            "moveDuplicatesToOtherList": move_duplicates_to_other_list})

    def start_prospect_import(self, kind: str, url: str, prospect_list_id: str, *,
                              quantity: Optional[int] = None,
                              campaign_id: Optional[str] = None,
                              can_create_duplicates: Optional[bool] = None,
                              move_duplicates_to_other_list: Optional[bool] = None) -> Any:
        """`POST /v1/imports` — a cloud import that reads LinkedIn with the user's
        account: `kind` ∈ linkedin_profile (one profile), linkedin_search,
        post_reactions, post_comments, post_reposts (`quantity` 1–1000). One import
        at a time, 20 a day; 202 `{importId}`. 409 `IMPORT_IN_PROGRESS` /
        `CLOUD_NOT_READY`."""
        return self._request("POST", "/v1/imports", json=self.build_import_body(
            kind, url, prospect_list_id, quantity=quantity, campaign_id=campaign_id,
            can_create_duplicates=can_create_duplicates,
            move_duplicates_to_other_list=move_duplicates_to_other_list))

    def list_imports(self, *, offset: Optional[int] = None,
                     limit: Optional[int] = None) -> Any:
        """`GET /v1/imports` — past cloud imports, newest first: `{items: [{id, origin,
        status, prospectListId, prospectListName, campaignId?, url?, requestedCount?,
        importedCount, duplicateCount, errorCount, createdAt?}], hasMore}`."""
        return self._request("GET", "/v1/imports", params=c.page(offset, limit))

    def get_current_import(self) -> Any:
        """`GET /v1/imports/current` — `{ongoingImport: {importId, prospectListId,
        prospectListName, quantity, progress: {scanned, imported, duplicates,
        errors}} | null}`."""
        return self._request("GET", "/v1/imports/current")

    def cancel_import(self, import_id: str) -> Any:
        """`DELETE /v1/imports/{id}` — stop the import in progress; prospects already
        added stay."""
        return self._request("DELETE", f"/v1/imports/{c.object_id(import_id, 'import_id')}")

    # --- working settings ---------------------------------------------------

    def get_working_settings(self) -> Any:
        """`GET /v1/working-settings` — `{timezone, days: [{day, start, end}]}`."""
        return self._request("GET", "/v1/working-settings")

    @staticmethod
    def build_working_settings_body(timezone: str, days: List[Dict[str, str]]) -> Dict[str, Any]:
        c.required(timezone, "timezone")
        if not isinstance(days, list) or len(days) > 7:
            raise ValueError("days must be a list of at most 7 {day, start, end}")
        for i, d in enumerate(days):
            if not isinstance(d, dict) or not d.get("start") or not d.get("end"):
                raise ValueError(f"days[{i}] needs day, start and end (HH:MM)")
            c.choice(d.get("day"), f"days[{i}].day", c.WEEK_DAYS)
        return {"timezone": timezone, "days": days}

    def update_working_settings(self, timezone: str, days: List[Dict[str, str]]) -> Any:
        """`PUT /v1/working-settings` — REPLACE every working setting: a day left out
        becomes a day off, an empty `days` stops every action. One range per day, on
        quarter hours (or 23:59)."""
        return self._request("PUT", "/v1/working-settings",
                             json=self.build_working_settings_body(timezone, days))

    # --- billing ------------------------------------------------------------

    def get_next_invoice(self) -> Any:
        """`GET /v1/billing/next-invoice` — `{plan: {name, periodicity}, trial,
        nextInvoice, endsAt, unpaidInvoice}`."""
        return self._request("GET", "/v1/billing/next-invoice")

    def get_credits(self) -> Any:
        """`GET /v1/billing/credits` — `{emailFinderCreditsLeft, monthlyQuota,
        resetDate}` (shared by the whole team)."""
        return self._request("GET", "/v1/billing/credits")
