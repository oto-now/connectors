"""Pure argument checks shared by the `/v1` mixins: they fail with `ValueError`
before any request, so a refused call costs none of the account's rate limit."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

from ...common.path_segment import path_segment

MAX_PAGE = 100
MAX_IDS = 1000          # prospectIds of move / do-not-contact / delete / campaigns
MAX_IMPORT_BY_URL = 100
MAX_CUSTOM_VARIABLES = 20
CUSTOM_VARIABLE_MAX_LEN = 1000

PROSPECTION_STATES = ("none", "replied", "interested", "not_interested",
                      "later_interested", "finalized")
CAMPAIGN_STATES = ("running", "paused", "archived")
LIST_SORTS = ("recently_created", "recently_updated", "alphabetical")
FILTERS = ("tags", "company", "job", "location", "country")
TEMPLATE_TYPES = ("message", "connect", "email")
IMPORT_KINDS = ("linkedin_profile", "linkedin_search", "post_reactions", "post_comments",
                "post_reposts")
DAILY_ACTIONS = ("linkedin_invitation", "linkedin_message", "linkedin_message_request",
                 "linkedin_visit", "linkedin_follow", "email", "email_finder")
WEEK_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
IN_CAMPAIGN_DNC = ("remove_from_campaign", "skip")
IN_CAMPAIGN_DELETE = ("delete", "skip")

_ID = re.compile(r"[0-9a-fA-F]{24}")
_SHORT_KEY = re.compile(r"\w[\w.-]{0,99}")
#: Argument → where its value is read, for the message of a refused one.
_SOURCES = {
    "campaign_id": "the `id` of a campaign, as the campaign list gives it",
    "campaign_ids": "the `id` of campaigns, as the campaign list gives them",
    "prospect_list_id": "the `id` of a prospect list, as the prospect lists give it",
    "from_prospect_list_id": "the `id` of a prospect list, as the prospect lists give it",
    "to_prospect_list_id": "the `id` of a prospect list, as the prospect lists give it",
    "prospect_id": "the `id` of a prospect, as a prospect search gives it",
    "prospect_ids": "the `id` of prospects, as a prospect search gives them",
    "sequence_template_id": "the `id` of a sequence template, as their list gives it",
    "message_template_id": "the `id` of a message template, as their list gives it",
    "email_account_id": "the `id` of an email account, as their list gives it",
    "import_id": "the `importId` of the import in progress",
    "step_id": "the `id` of a step, as its campaign gives it",
    "key": "the `key` of a custom variable, as their list gives it",
}


def required(value: Any, name: str) -> Any:
    if value is None or value == "" or value == [] or value == {}:
        raise ValueError(f"{name} is required")
    return value


def _refused(value: Any, name: str, shape: str) -> ValueError:
    source = _SOURCES.get(name)
    return ValueError(f"{name} must be {shape}" + (f": {source}" if source else "")
                      + f" (got {str(value)[:60]!r})")


def object_id(value: Any, name: str) -> str:
    """A required Waalaxy id: 24 hexadecimal characters, surrounding spaces removed."""
    required(value, name)
    text = value.strip() if isinstance(value, str) else ""
    if not _ID.fullmatch(text):
        raise _refused(value, name, "24 hexadecimal characters")
    return path_segment(text, name)


def optional_id(value: Any, name: str) -> Optional[str]:
    """`object_id`, or `None` when the argument is left out (`None`). An empty string is
    refused: dropping it would silently change what the call covers."""
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        raise ValueError(f"{name} is empty: leave it out, or give {_SOURCES[name]}")
    return object_id(value, name)


def short_key(value: Any, name: str) -> str:
    """A required step id or custom variable key (1 to 100 characters)."""
    required(value, name)
    text = value.strip() if isinstance(value, str) else ""
    if not _SHORT_KEY.fullmatch(text):
        raise _refused(value, name, "1 to 100 letters or digits")
    return path_segment(text, name)


def choice(value: Optional[str], name: str, allowed: Iterable[str]) -> Optional[str]:
    if value is not None and value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)} (got {value!r})")
    return value


def page(offset: Optional[int], limit: Optional[int]) -> Dict[str, Any]:
    if offset is not None and (not isinstance(offset, int) or offset < 0):
        raise ValueError("offset must be an integer >= 0")
    if limit is not None and (not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE):
        raise ValueError(f"limit must be an integer from 1 to {MAX_PAGE}")
    return {"offset": offset, "limit": limit}


def ids(values: Optional[List[str]], name: str, maximum: int = MAX_IDS) -> List[str]:
    if isinstance(values, str):
        raise ValueError(f"{name} must be a list of ids")
    values = list(values or [])
    if not values:
        raise ValueError(f"{name} must contain at least one id")
    if len(values) > maximum:
        raise ValueError(f"{name}: at most {maximum} ids per call (got {len(values)})")
    return [object_id(v, name) for v in values]


def compact(body: Dict[str, Any]) -> Dict[str, Any]:
    """`body` without its `None` values (a field left out stays as it is upstream)."""
    return {k: v for k, v in body.items() if v is not None}
