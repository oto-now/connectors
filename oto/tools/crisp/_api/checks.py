"""Argument checks shared by the reads (`client.py`) and the writes (`writes.py`)."""
from __future__ import annotations

from typing import Any, Optional

from ...common.path_segment import path_segment


def segment(value: Any, name: str, slashes: Optional[str] = None) -> str:
    """One path segment, a validated text (`path_segment`); `@` kept, so that an email stays readable."""
    if not isinstance(value, str):
        raise ValueError(f"`{name}` must be a non-empty string; got {value!r}.")
    return path_segment(value, name, slashes=slashes, safe="@")


def person_segment(value: Any) -> str:
    """A contact in a path: its people_id, or its email, which may hold a `/`."""
    return segment(value, "people_id", slashes="refused")


def choice(value: Optional[str], name: str, allowed: tuple) -> Optional[str]:
    if value is None:
        return None
    if value not in allowed:
        raise ValueError(f"`{name}` invalid: {value!r}. Accepted values: "
                         + ", ".join(repr(a) for a in allowed))
    return value


def text(value: Any, name: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"`{name}` must be a non-empty string; got {value!r}.")
    return value
