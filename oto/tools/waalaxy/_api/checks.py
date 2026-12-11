"""Pure argument checks shared by the `/v1` mixins: they fail with `ValueError`
before any request, so a refused call costs none of the account's rate limit."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import quote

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


def required(value: Any, name: str) -> Any:
    if value is None or value == "" or value == [] or value == {}:
        raise ValueError(f"{name} is required")
    return value


def seg(value: Any, name: str) -> str:
    """A required id, escaped to stay ONE path segment."""
    return quote(str(required(value, name)), safe="")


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
    values = list(values or [])
    if not values:
        raise ValueError(f"{name} must contain at least one id")
    if len(values) > maximum:
        raise ValueError(f"{name}: at most {maximum} ids per call (got {len(values)})")
    if not all(isinstance(v, str) and v for v in values):
        raise ValueError(f"{name} must be a list of non-empty string ids")
    return values


def compact(body: Dict[str, Any]) -> Dict[str, Any]:
    """`body` without its `None` values (a field left out stays as it is upstream)."""
    return {k: v for k, v in body.items() if v is not None}
