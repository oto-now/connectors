"""The path a generic method is given (`client.fetch("quotes/12")`): it leaves as it was given, or not at all."""
from __future__ import annotations

from typing import Any

from .path_segment import KEPT, PathSegmentRefused, path_segment


def plain_path(path: Any, name: str) -> str:
    """`path`, checked segment by segment; refused when a character of it would end the path or need an encoding."""
    if path_segment(path, name, slashes=KEPT) != path:
        raise PathSegmentRefused(f"{name} must be a plain path: give its query apart, and no encoded character.")
    return path_segment(path, name, slashes=KEPT)
