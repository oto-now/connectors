"""One value placed in the path of a request: the only function that writes it there.

A value is validated, then percent-encoded. It is refused when it is not one segment:

- empty or blank, `.` or `..`;
- holding a `/`, a `\\`, a `%`, a control character or half a surrogate pair.

`slashes` declares a value whose `/` are its own, in the code or the description that places it, never guessed from the value:

- `"kept"`: the value is a path (`guides/install`): its segments are validated and encoded one by one, its `/` kept. An
  empty segment (a leading, trailing or double `/`) is refused;
- `"encoded"`: the value is one segment that holds `/` (a site address, a name typed by a person), encoded with the
  rest. Only for a service that documents it: another may decode `%2F` before it chooses the route, and reach another
  object;
- `"refused"`: the value may hold a `%` or a `\\`, never a `/`, not even percent-encoded.

A value so declared may hold a `%` (a file name, a rate): it is then validated as given, percent-decoded once, and
decoded twice; it leaves with its own `%` written `%25`. A `\\` is encoded too, except in a path (`"kept"`).

`pattern` is the exact form of the value, when the vendor documents one: a regular expression the whole value matches,
written with explicit classes (`[0-9]`, never `\\d` nor `\\w`), which both languages read alike.

The twin of `ts/src/path-segment.ts`: both play the common cases of `connectors/_cases/path_segment.yaml`. A refusal
names the argument, never its value, which may be personal (an email address).
"""
from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import quote

#: What `encodeURIComponent` leaves as is beside letters, digits and `-_.~`.
SAFE = "!*'()"

KEPT = "kept"
ENCODED = "encoded"
REFUSED = "refused"

_BLANK = re.compile(r"[\s\ufeff]*")
# Half a surrogate pair cannot be written in UTF-8; `%c2%80` to `%c2%9f` are the control characters U+0080 to U+009F.
_FORBIDDEN = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]|%c2%[89][0-9a-f]", re.IGNORECASE)
_SEPARATOR = re.compile(r"[/\\]")
#: A segment some server reads as `.` or `..`: it may trim the spaces around it, drop what follows a `;`, or, when it
#: decodes twice, end the path at a `?` or a `#`.
DOT_SEGMENT = re.compile(r"[\s\ufeff]*\.\.?[\s\ufeff]*(?:[;?#]|\Z)")
_ESCAPE = re.compile(r"%([0-7][0-9a-f])", re.IGNORECASE)


class PathSegmentRefused(ValueError):
    """A value that cannot be placed in a path: nothing was sent."""


def _decoded(text: str) -> str:
    """The text percent-decoded once, its ASCII escapes only: every character refused is ASCII."""
    return _ESCAPE.sub(lambda match: chr(int(match.group(1), 16)), text)


def _check(text: str, name: str, slashes: Optional[str]) -> None:
    if slashes is None and "%" in text:
        raise PathSegmentRefused(f"{name} must not hold a percent sign: give the value exactly as the service returns it, not percent-encoded.")
    once = _decoded(text)
    for read in (text, once, _decoded(once)):
        if _FORBIDDEN.search(read):
            raise PathSegmentRefused(f"{name} must not hold a control character: give the value exactly as the service returns it.")
        if "\\" in read and slashes in (None, KEPT):
            raise PathSegmentRefused(f"{name} must not hold a backslash: give the value exactly as the service returns it.")
        if _BLANK.fullmatch(read):
            how = "give the path without a slash at its start or its end, nor two in a row." if slashes == KEPT else "give the one a list or search function returns."
            raise PathSegmentRefused(f"{name} must not be empty: {how}")
        if "/" in read and slashes != ENCODED:
            how = "the service does not say how it reads one here. Give an identifier without a slash, or do it in the service itself." if slashes == REFUSED else "give the identifier alone, not a path nor an address."
            raise PathSegmentRefused(f"{name} must not hold a slash: {how}")
        if any(DOT_SEGMENT.match(part) for part in _SEPARATOR.split(read)):
            raise PathSegmentRefused(f"{name} must not be '.' or '..', nor hold one as a path segment: give the value exactly as the service returns it.")


def path_segment(value: Any, name: str, *, slashes: Optional[str] = None, pattern: Optional[str] = None,
                 safe: str = SAFE) -> str:
    """`value`, a string or an integer, validated and percent-encoded for its place in a path.

    `name` is the argument, for the refusal. `safe` lists the characters a vendor wants unencoded (`@` in an email),
    never `/`, `%`, `?`, `#` nor a backslash.
    """
    if slashes not in (None, KEPT, ENCODED, REFUSED):
        raise TypeError(f"slashes is {KEPT!r}, {ENCODED!r}, {REFUSED!r} or None, not {slashes!r}")
    if set(safe) & set("/\\%?#"):
        raise TypeError(f"safe must not list a character that ends or escapes a segment: {safe!r}")
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise PathSegmentRefused(f"{name} must be a text or an integer: give the one a list or search function returns.")
    text = str(value)
    parts = text.split("/") if slashes == KEPT else [text]
    for part in parts:
        _check(part, name, slashes)
    if pattern is not None and not re.fullmatch(pattern, text, re.ASCII):
        raise PathSegmentRefused(f"{name} does not have the expected form: give the value exactly as the service returns it.")
    return "/".join(quote(part, safe=safe) for part in parts)
