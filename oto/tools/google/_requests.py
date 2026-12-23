"""The requests of the Google API library (`googleapiclient`), their path validated.

The library writes and encodes the identifiers of a path itself: they are validated on the
address it built, before anything is sent. `build(..., requestBuilder=GoogleRequest)`.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import unquote, urlsplit

from googleapiclient.http import HttpRequest

from ..common.path_segment import PathSegmentRefused, path_segment

#: The words of a path that an identifier follows, to name it in a refusal.
_BEFORE = frozenset({
    "attachments", "calendars", "comments", "datasets", "documents", "drafts", "drives", "events", "files", "filters",
    "history", "jobs", "labels", "lists", "members", "messages", "permissions", "presentations", "projects", "reactions",
    "replies", "revisions", "sheets", "spaces", "spreadsheets", "tables", "tasks", "threads", "users", "values"})


class GoogleRequest(HttpRequest):
    """A request whose every path segment is a validated identifier."""

    def __init__(self, http: Any, postproc: Any, uri: str, *args: Any, **kwargs: Any):
        if "#" in uri or uri.count("?") > 1:
            raise PathSegmentRefused("identifier must not hold '#' nor '?': give the one a list or search function returns.")
        address = urlsplit(uri)
        parts = address.path.split("/")
        for before, part in zip(parts, parts[1:]):
            # A range starts with the name of a tab, which may hold a `/`: Google's discovery document writes `{range}`,
            # a variable of one segment that "the server side" decodes (googleapis, `google/api/http.proto`).
            of_a_range = address.netloc == "sheets.googleapis.com" and before == "values"
            name = "range" if of_a_range else f"identifier in {before}" if before in _BEFORE else "identifier"
            for text in {part, part.split(":")[0]}:  # `{documentId}:batchUpdate`
                path_segment(unquote(text), name, slashes="encoded" if of_a_range else "refused")
        super().__init__(http, postproc, uri, *args, **kwargs)
