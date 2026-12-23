"""Reading an address as `requests` will send it, before judging its host.

`urllib.parse` and `requests` do not split every address the same way: a check that reads the raw text can judge one
host while the request leaves for another. Any check of a host made before sending something reads the address here.
"""
from __future__ import annotations

import re
from urllib.parse import SplitResult, urlsplit

import requests

_FORBIDDEN = re.compile(r"[\\\x00-\x1f\x7f]")


def sent_url(url: str, name: str = "url") -> SplitResult:
    """The parts of `url` once prepared by `requests`, the host in lowercase ASCII (`.hostname`). Raises `ValueError`,
    without repeating the address, unless it is an http(s) address with a host, no user information, no backslash and
    no control character."""
    try:
        if not isinstance(url, str) or _FORBIDDEN.search(url):
            raise ValueError
        parts = urlsplit(requests.Request("GET", url).prepare().url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError
        if "@" in parts.netloc or "@" in urlsplit(url).netloc:
            raise ValueError
    except ValueError:
        raise ValueError(f"`{name}` is not a plain http(s) address: give the whole address, https://host/path, without a user name.") from None
    return parts
