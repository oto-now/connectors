"""The path segments of the Resend API: an id, or a contact named by its id or its email."""
from __future__ import annotations

from typing import Any, Optional

from ...common.path_segment import path_segment


def segment(value: Any, name: str, slashes: Optional[str] = None) -> str:
    """One path segment, a validated text (`path_segment`). `@` stays as is, the form the API documents for an
    email in the path."""
    if not isinstance(value, str):
        raise ValueError(f"`{name}` must be a string; got {value!r}.")
    return path_segment(value.strip(), name, slashes=slashes, safe="@")


def contact_segment(value: Any) -> str:
    """A contact's id, or its email, which may hold a `/`."""
    return segment(value, "contact", slashes="refused")
