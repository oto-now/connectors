"""What the mixins of `PipecornClient` share: an id that lands in a path, a page of an index."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ...common.path_segment import path_segment

#: The most rows one page of an index returns (`per_page`).
INDEX_PAGE_MAX = 500

# An id lands in the path: a UUID, so that no value can reshape the URL.
_UUID = re.compile(r"^[0-9a-fA-F-]{36}$")
# A cursor is Pipecorn's opaque base64url token.
_CURSOR = re.compile(r"^[A-Za-z0-9_=-]+$")


def uuid(name: str, value: Any) -> str:
    ident = value.strip() if isinstance(value, str) else ""
    if not _UUID.match(ident):
        raise ValueError(f"`{name}` must be a Pipecorn id (a UUID).")
    return path_segment(ident, name)


def page_query(page: Optional[int], per_page: Optional[int], cursor: Optional[str],
               first: Optional[List[tuple]] = None) -> str:
    """`?…` of an index read — `first` (name, value) pairs go before the page — or ''."""
    params: List[tuple] = list(first or [])
    if page is not None:
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise ValueError(f"`page` must be an integer of 1 or more; got {page!r}.")
        params.append(("page", page))
    if per_page is not None:
        if isinstance(per_page, bool) or not isinstance(per_page, int) or not 1 <= per_page <= INDEX_PAGE_MAX:
            raise ValueError(f"`per_page` must be an integer from 1 to {INDEX_PAGE_MAX}; got {per_page!r}.")
        params.append(("per_page", per_page))
    if cursor is not None:
        if not isinstance(cursor, str) or not _CURSOR.match(cursor.strip()):
            raise ValueError("`cursor` must be the `pagination.next_cursor` a page returned.")
        params.append(("cursor", cursor.strip()))
    query = "&".join(f"{k}={str(v).lower() if isinstance(v, bool) else v}" for k, v in params)
    return f"?{query}" if query else ""


def body_of(given: Dict[str, Any]) -> Dict[str, Any]:
    """The keys given, the others left out."""
    return {k: v for k, v in given.items() if v is not None}
