"""One numeric identifier, read without rounding: the number that leaves is the number that was given.

`int()` answers another identifier than the one given for `True` (1), `1.9` (1) and `"1_2"` (12): a write would then
reach another object. Those are refused, before a request.
"""
from __future__ import annotations

import re
from typing import Any

from .path_segment import PathSegmentRefused

_DIGITS = re.compile(r"[0-9]{1,19}")
#: Above it, a float no longer tells one integer from the next.
_EXACT = 2 ** 53


def integer_id(value: Any, name: str) -> int:
    """`value`, a positive integer or its ASCII digits, as an integer.

    A float without a fraction (`42.0`) is that integer: JSON has one kind of number. The refusal names the argument,
    never its value.
    """
    number = 0
    if isinstance(value, str) and _DIGITS.fullmatch(value.strip()):
        number = int(value)
    elif isinstance(value, int) and not isinstance(value, bool):
        number = value
    elif isinstance(value, float) and value.is_integer() and value < _EXACT:
        number = int(value)
    if number < 1:
        raise PathSegmentRefused(f"{name} must be a whole number: give the id a list or search function returns.")
    return number
