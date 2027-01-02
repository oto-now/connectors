"""The argument helpers every Allo call family shares: a path segment, a closed list, a page size, a body or a
query without its absent values, and the removal of what never reaches the agent: an audio address (a call's
recording, a voice's sample) or a secret (a webhook's signing secret)."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from ...common.path_segment import path_segment
from ..const import MAX_SIZE, RECORDING_ADDRESS_FIELDS


def _segment(value: Any, name: str) -> str:
    """Validated identifier, percent-encoded for its place in a path. The key of a tag or of a field comes from a name."""
    slashes = "refused" if name in ("key", "tag", "tag_id") else None
    return path_segment(value.strip() if isinstance(value, str) else value, name, slashes=slashes)


def _choice(name: str, value: Optional[str], allowed: tuple) -> Optional[str]:
    if value is None:
        return None
    if value not in allowed:
        raise ValueError(f"`{name}` must be one of {', '.join(allowed)}.")
    return value


def _size(size: Optional[int]) -> Optional[int]:
    if size is not None and not 1 <= int(size) <= MAX_SIZE:
        raise ValueError(f"`size` must be from 1 to {MAX_SIZE}.")
    return size


def _clean(values: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in values.items() if v is not None}


def _some(name: str, values: Dict[str, Any]) -> Dict[str, Any]:
    """A partial update: at least one field given, or nothing would change."""
    if not _clean(values):
        raise ValueError(f"`{name}` changes nothing: give at least one field.")
    return values


def _without_fields(item: Any, fields: Tuple[str, ...]) -> None:
    """Remove `fields` from one item; anything but an object is left as is."""
    if isinstance(item, dict):
        for field in fields:
            item.pop(field, None)


def _items_without(answer: Any, *, under: Optional[str] = None,
                   fields: Tuple[str, ...] = RECORDING_ADDRESS_FIELDS) -> Any:
    """The answer whose items (`data`, one object or a list), or the `under` key of each, lost `fields` (a call's
    recording addresses by default); the rest of the answer (`pagination`) is kept."""
    if isinstance(answer, dict):
        data = answer.get("data")
        for entry in data if isinstance(data, list) else [data]:
            _without_fields(entry.get(under) if under and isinstance(entry, dict) else entry, fields)
    return answer


def _without_addresses(value: Any) -> Any:
    """The same answer without a call's recording fields nor any web address, at any depth: for an answer whose shape Allo
    does not publish."""
    if isinstance(value, dict):
        return {key: _without_addresses(held) for key, held in value.items()
                if key not in RECORDING_ADDRESS_FIELDS and not _is_address(held)}
    if isinstance(value, list):
        return [_without_addresses(held) for held in value if not _is_address(held)]
    return value


def _is_address(value: Any) -> bool:
    return isinstance(value, str) and "://" in value
